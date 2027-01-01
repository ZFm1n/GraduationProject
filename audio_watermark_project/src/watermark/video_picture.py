"""Blind picture watermark using small changes to luminance DCT coefficients."""
from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
import os
import struct
import subprocess
from tempfile import TemporaryFile
from threading import Timer
from zlib import crc32

import numpy as np
from scipy.fft import dctn, idctn

from src.video import FFmpegError, VIDEO_INPUT_TYPES, get_tool_path, probe_media
from .copyright_id import copyright_id_to_code

MAX_TEXT_BYTES = 48
HEADER = struct.Struct(">4sHB")
MAGIC = b"PVW1"
ROBUST_MAGIC = b"PVW2"
PICTURE_WATERMARK_VERSION = 2
PAYLOAD_SIZE = HEADER.size + MAX_TEXT_BYTES
PACKET_BITS = (PAYLOAD_SIZE + 4) * 8
QUANTUM = 28
SINGLE_COPY_QUANTUM = 40
SCAN_FRAMES = 24
ROBUST_SCAN_FRAMES = 32
ROBUST_QUANTUM = 48
ROBUST_SINGLE_COPY_QUANTUM = 56
HDR_TRANSFERS = {"smpte2084", "arib-std-b67"}
ROBUST_MASK = np.random.default_rng(819).integers(0, 2, PACKET_BITS, dtype=np.uint8)
ROBUST_SIGN = 1 - 2 * ROBUST_MASK.astype(np.int8)

# The difference of the first horizontal and vertical AC coefficients. Using
# its spatial basis avoids computing unrelated DCT coefficients.
ROBUST_BASIS = np.zeros((8, 8), np.float32)
ROBUST_BASIS[0, 1] = 1
ROBUST_BASIS[1, 0] = -1
ROBUST_BASIS = idctn(ROBUST_BASIS, norm="ortho")


@dataclass(frozen=True)
class PictureFormat:
    width: int
    height: int
    fps: Fraction
    transfer: str
    color_range: str
    hdr_metadata: tuple[str, ...] = ()
    audio_options: tuple[str, ...] = ()

    @property
    def hdr(self):
        return self.transfer in HDR_TRANSFERS

    @property
    def pixel_format(self):
        return "yuv420p10le" if self.hdr else "yuv420p"

    @property
    def dtype(self):
        return np.dtype("<u2" if self.hdr else "u1")

    @property
    def frame_bytes(self):
        return self.width * self.height * 3 // 2 * self.dtype.itemsize

    @property
    def max_sample(self):
        return 1023 if self.hdr else 255


def _packet(identifier, custom_text, magic=MAGIC):
    code = copyright_id_to_code(identifier)
    message = custom_text.encode("utf-8")
    if len(message) > MAX_TEXT_BYTES:
        raise ValueError("自定义水印最多 48 字节，通常可填写 16 个汉字。")
    payload = HEADER.pack(magic, code, len(message)) + message.ljust(MAX_TEXT_BYTES, b"\0")
    return np.unpackbits(np.frombuffer(payload + struct.pack(">I", crc32(payload)), dtype=np.uint8))


def _decode(bits, expected_magic=MAGIC):
    raw = np.packbits(bits).tobytes()
    payload, check = raw[:PAYLOAD_SIZE], raw[PAYLOAD_SIZE:]
    if struct.pack(">I", crc32(payload)) != check:
        return None
    magic, code, length = HEADER.unpack_from(payload)
    if magic != expected_magic or code > 999 or length > MAX_TEXT_BYTES:
        return None
    try:
        message = payload[HEADER.size:HEADER.size + length].decode("utf-8")
    except UnicodeDecodeError:
        return None
    return f"MUSIC{code:03d}", message


def _reject_dynamic_hdr(side_data):
    if any(any(marker in data.get("side_data_type", "").lower()
               for marker in ("dovi", "dolby vision", "hdr10+", "smpte2094", "smpte 2094"))
           for data in side_data):
        raise ValueError("画面水印支持 HDR10 和 HLG，暂不支持带动态元数据的 HDR10+ 或杜比视界。")


def _hdr_metadata(side_data):
    # x265 takes chromaticities in 1/50000 units and luminance in 1/10000 nit units.
    by_type = {data["side_data_type"]: data for data in side_data}
    options = []
    mastering = by_type.get("Mastering display metadata")
    if mastering:
        display = "".join(
            f"{label}({round(Fraction(mastering[name + '_x']) * 50000)},"
            f"{round(Fraction(mastering[name + '_y']) * 50000)})"
            for label, name in (("G", "green"), ("B", "blue"), ("R", "red"), ("WP", "white_point"))
        )
        peak = round(Fraction(mastering["max_luminance"]) * 10000)
        black = round(Fraction(mastering["min_luminance"]) * 10000)
        options.append(f"master-display={display}L({peak},{black})")
    light = by_type.get("Content light level metadata")
    if light:
        options.append(f"max-cll={light['max_content']},{light['max_average']}")
    return tuple(options)


def _picture_format(source, *, exporting=False):
    extension = source.suffix.lower().removeprefix(".")
    if extension not in VIDEO_INPUT_TYPES:
        raise ValueError("画面水印支持 MP4、MOV 和 WebM 视频。")
    streams = probe_media(source)["streams"]
    video = next((s for s in streams if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if not video:
        raise ValueError("文件没有可用的视频画面。")
    width, height = video["width"], video["height"]
    if width % 2 or height % 2 or (width // 8) * (height // 8) < PACKET_BITS:
        raise ValueError("视频宽高须为偶数，建议画面至少为 320×180。")
    side_data = video.get("side_data_list", [])
    _reject_dynamic_hdr(side_data)
    rotation = next((item["rotation"] for item in side_data if "rotation" in item), 0)
    if rotation % 90:
        raise ValueError("请先把视频旋转方向保存到画面中，再嵌入或检测水印。")
    if rotation % 180:
        width, height = height, width
    try:
        average = video.get("avg_frame_rate", "0/0")
        fps = Fraction(video.get("r_frame_rate", "0") if average in {"0/0", "0/1"} else average)
    except (ValueError, ZeroDivisionError):
        raise ValueError("无法确定视频帧率。") from None
    if fps <= 0:
        raise ValueError("无法确定视频帧率。")
    audio_options = []
    if exporting and extension != "mp4":
        tracks = (s for s in streams if s["codec_type"] == "audio")
        for index, track in enumerate(tracks):
            if track.get("codec_name") != "aac":
                audio_options.extend((f"-c:a:{index}", "aac", f"-b:a:{index}", "192k"))
    transfer = video.get("color_transfer", "unknown")
    if transfer not in HDR_TRANSFERS:
        if video.get("pix_fmt") not in {"yuv420p", "yuvj420p", "yuv422p", "yuv444p", "nv12"}:
            raise ValueError("画面水印支持常见的 8 位 SDR，以及 10 位 HDR10 和 HLG 视频。")
        return PictureFormat(width, height, fps, transfer, "tv", audio_options=tuple(audio_options))
    if (video.get("pix_fmt") not in {"yuv420p10le", "p010le"}
            or video.get("color_primaries") != "bt2020" or video.get("color_space") != "bt2020nc"):
        raise ValueError("HDR 画面须为 10 位 4:2:0，并带有 BT.2020 色域和非恒定亮度矩阵标记。")
    if exporting:
        sampled = probe_media(source, video_frame_sample=True).get("frames", [])
        side_data = [*side_data, *(data for frame in sampled for data in frame.get("side_data_list", []))]
        _reject_dynamic_hdr(side_data)
    color_range = "pc" if video.get("color_range") == "pc" else "tv"
    return PictureFormat(width, height, fps, transfer, color_range,
                         _hdr_metadata(side_data) if exporting else (), tuple(audio_options))


def _positions(width, height):
    cols = width // 8
    blocks = cols * (height // 8)
    count = PACKET_BITS * min(5, blocks // PACKET_BITS)
    order = np.random.default_rng(848).choice(blocks, count, replace=False)
    side = np.arange(8)
    return (order[:, None, None] // cols * 8 + side[None, :, None],
            order[:, None, None] % cols * 8 + side[None, None, :])


@contextmanager
def _ffmpeg(args, timeout, *, read=False, write=False):
    command = [str(get_tool_path("ffmpeg")), "-hide_banner", "-loglevel", "error",
               "-nostdin", *map(str, args)]
    with TemporaryFile() as errors:
        kwargs = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
        with subprocess.Popen(command, stdin=subprocess.PIPE if write else subprocess.DEVNULL,
                              stdout=subprocess.PIPE if read else subprocess.DEVNULL,
                              stderr=errors, **kwargs) as child:
            def interrupt():
                if child.poll() is None:
                    child.kill()

            timer = Timer(timeout, interrupt)
            timer.daemon = True
            timer.start()
            try:
                yield child
                if child.stdin and not child.stdin.closed:
                    child.stdin.close()
                if child.wait():
                    errors.seek(0)
                    detail = errors.read(2048).decode(errors="replace")
                    raise FFmpegError(f"视频画面处理失败或超时。{detail}")
            except OSError as exc:
                interrupt()
                raise FFmpegError("视频画面处理失败或超时。") from exc
            finally:
                timer.cancel()
                interrupt()


def _raw_args(source, picture, limit=None, fps=None):
    args = ["-i", source, "-map", "0:V:0", "-an", "-sn"]
    filters = [] if picture.hdr else ["scale=in_range=auto:out_range=tv"]
    if fps is not None:
        filters.append(f"fps={fps}")
    if filters:
        args.extend(["-vf", ",".join(filters)])
    if limit is not None:
        args.extend(["-frames:v", limit])
    return [*args, "-vsync", "0", "-pix_fmt", picture.pixel_format, "-f", "rawvideo", "-"]


def _encoder_options(picture):
    if not picture.hdr:
        return ["-c:v", "libx264", "-preset", "fast", "-crf", "14", "-color_range", "tv"]
    extra = ["pools=4", "log-level=error", *picture.hdr_metadata]
    if picture.transfer == "smpte2084":
        extra.append("hdr10=1")
    return ["-c:v", "libx265", "-profile:v", "main10", "-preset", "fast", "-crf", "12",
            "-tag:v", "hvc1", "-color_primaries", "bt2020", "-colorspace", "bt2020nc",
            "-color_trc", picture.transfer, "-color_range", picture.color_range,
            "-x265-params", ":".join(extra)]


def _quantum(robust, copies, picture):
    if robust:
        step = ROBUST_QUANTUM if copies > 1 else ROBUST_SINGLE_COPY_QUANTUM
    else:
        step = QUANTUM if copies > 1 else SINGLE_COPY_QUANTUM
    return step * (4 if picture.hdr else 1)


def _luma(raw, picture):
    if len(raw) != picture.frame_bytes:
        raise FFmpegError("视频包含不完整的画面帧。")
    return np.frombuffer(raw, dtype=picture.dtype, count=picture.width * picture.height).reshape(
        picture.height, picture.width)


def embed_picture(source: Path, target: Path, identifier, custom_text="", *, timeout=600):
    bits = _packet(identifier, custom_text, ROBUST_MAGIC) ^ ROBUST_MASK
    picture = _picture_format(source, exporting=True)
    width, height, fps = picture.width, picture.height, picture.fps
    block_positions = _positions(width, height)
    copies = len(block_positions[0]) // PACKET_BITS
    repeated = np.tile(bits, copies)
    quantum = _quantum(True, copies, picture)
    # Preserve chroma and pass any original audio through. Raw frames are streamed.
    encoder = ["-n", "-f", "rawvideo", "-pix_fmt", picture.pixel_format, "-s", f"{width}x{height}",
               "-r", str(fps), "-i", "-", "-i", source, "-map", "0:v:0", "-map", "1:a?",
               *_encoder_options(picture), "-c:a", "copy", *picture.audio_options,
               "-movflags", "+faststart", target]
    decoder = _raw_args(source, picture, fps=fps)
    with _ffmpeg(encoder, timeout, write=True) as writer, _ffmpeg(decoder, timeout, read=True) as reader:
        while raw := reader.stdout.read(picture.frame_bytes):
            frame = bytearray(raw)
            luma = _luma(frame, picture)
            blocks = luma[block_positions].astype(np.float32)
            difference = np.einsum("bij,ij->b", blocks, ROBUST_BASIS)
            target_value = (2 * np.rint((difference / quantum - repeated) / 2) + repeated) * quantum
            correction = (target_value - difference) / 2
            blocks += correction[:, None, None] * ROBUST_BASIS
            luma[block_positions] = np.rint(blocks).clip(0, picture.max_sample)
            writer.stdin.write(frame)


def _picture_votes(blocks, quantum, robust):
    if robust:
        difference = np.einsum("bij,ij->b", blocks, ROBUST_BASIS)
    else:
        coeff = dctn(blocks, axes=(-2, -1), norm="ortho")
        difference = coeff[:, 2, 3] - coeff[:, 3, 2]
    votes = -np.cos(np.pi * difference / quantum).reshape(-1, PACKET_BITS).sum(axis=0)
    return votes * ROBUST_SIGN if robust else votes


def detect_picture(source: Path, *, timeout=600, legacy_only=False):
    picture = _picture_format(source)
    positions = _positions(picture.width, picture.height)
    copies = len(positions[0]) // PACKET_BITS
    profiles = [(False, MAGIC, SCAN_FRAMES)]
    if not legacy_only:
        profiles.append((True, ROBUST_MAGIC, ROBUST_SCAN_FRAMES))
    profiles = [(robust, magic, count, _quantum(robust, copies, picture), np.zeros(PACKET_BITS))
                for robust, magic, count in profiles]
    candidates = set()
    limit = SCAN_FRAMES if legacy_only else ROBUST_SCAN_FRAMES
    index = 0
    with _ffmpeg(_raw_args(source, picture, limit), timeout, read=True) as reader:
        while raw := reader.stdout.read(picture.frame_bytes):
            blocks = _luma(raw, picture)[positions].astype(np.float32)
            for robust, magic, count, quantum, accumulated in profiles:
                if index < count:
                    evidence = _picture_votes(blocks, quantum, robust)
                    accumulated += evidence
                    for votes in (evidence, accumulated):
                        value = _decode(votes > 0, magic)
                        if value:
                            candidates.add(value)
            index += 1
    return candidates.pop() if len(candidates) == 1 else None
