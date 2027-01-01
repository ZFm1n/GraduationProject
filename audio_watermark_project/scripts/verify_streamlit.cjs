/* Run with Node, Playwright and EDGE_BINARY. Browser and server live only for this test. */
const { chromium } = require("playwright");
const { once } = require("node:events");
const { spawn, execFileSync } = require("node:child_process");
const fs = require("node:fs/promises");
const path = require("node:path");
const assert = require("node:assert/strict");
const net = require("node:net");

async function main() {
  const root = path.resolve(__dirname, "..");
  const out = path.join(root, "results", "streamlit", String(Date.now()));
  await fs.mkdir(out, { recursive: true });
  const socket = net.createServer();
  await new Promise(resolve => socket.listen(0, "127.0.0.1", resolve));
  const port = socket.address().port;
  await new Promise(resolve => socket.close(resolve));
  const url = "http://127.0.0.1:" + port;
  const startServer = () => spawn(path.join(root, ".venv/Scripts/python.exe"),
    ["-m", "streamlit", "run", "app.py", "--server.address", "127.0.0.1",
      "--server.port", String(port), "--server.headless", "true"],
    { cwd: root, windowsHide: true, stdio: ["ignore","inherit","inherit"],
      env: { ...process.env, WATERMARK_REGISTRY_DB: path.join(out, "registry.sqlite3"),
        WATERMARK_ENABLE_PICTURE: process.env.PICTURE_VIDEO_PATH || process.env.HDR_VIDEO_PATH ? "1" : "0" } });
  let server = startServer();
  async function stopServer() {
    if (server.exitCode === null && server.signalCode === null) {
      const exiting = once(server, "exit");
      server.kill();
      await exiting;
    }
  }
  async function ready() {
    for (let i = 0; i < 100; i++) {
      if (await fetch(url + "/_stcore/health").then(r => r.ok).catch(() => false)) return;
      await new Promise(resolve => setTimeout(resolve, 250));
    }
    throw new Error("Streamlit server failed its health check");
  }
  let browser;
  try {
    await ready();
    browser = await chromium.launch({ executablePath: process.env.EDGE_BINARY, headless: true });
    const creator = await browser.newContext({viewport:{width:1280,height:900}});
    const page = await creator.newPage();
    const packagedSample = path.join(root, "samples", "未加水印示例.mp4");
    const negative = await fs.access(packagedSample).then(() => packagedSample, () =>
      path.join(root, "results/stage4_aac/20261229_174004_931841/example/negative/export.mp4"));
    page.on("pageerror", error => console.error(error));
    await page.goto(url);
    try { await page.getByText("拖动文件到这里", {exact:true}).waitFor({timeout:20000}); }
    catch (error) {
      console.error(await page.locator("body").innerText());
      await page.screenshot({path:path.join(out,"workspace-error.png")});
      throw error;
    }
    await page.getByText("V0.5 · 跨帧音频水印", {exact:true}).waitFor();
    if (!process.env.PICTURE_VIDEO_PATH && !process.env.HDR_VIDEO_PATH) {
      assert.equal(await page.getByText("视频画面", {exact:true}).count(), 0);
    }
    await page.screenshot({path:path.join(out,"workspace-export.png")});
    const choice = page.waitForEvent("filechooser");
    await page.getByRole("button",{name:"选择文件"}).click();
    await (await choice).setFiles(negative);
    try { await page.locator("button:enabled").filter({hasText:"登记并导出"}).waitFor({timeout:12000}); }
    catch (err) {console.log(await page.locator("body").innerText()); throw err;}
    await page.getByLabel("版权编号", {exact:true}).fill("MUSIC731");
    await page.getByLabel("作品名", {exact:true}).fill("界面验收样例");
    await page.getByLabel("登记持有人", {exact:true}).fill("测试登记人");
    await page.getByRole("button", {name:"登记并导出"}).click();
    await page.getByText("MUSIC731 已登记并导出").waitFor();
    const download = page.waitForEvent("download");
    await page.getByText("下载含水印 MP4", {exact:true}).click();
    const product = path.join(out, "export.mp4");
    await (await download).saveAs(product);
    const wavDownload = page.waitForEvent("download");
    await page.getByText("下载含水印 WAV", {exact:true}).click();
    const wavProduct = path.join(out, "export.wav");
    await (await wavDownload).saveAs(wavProduct);
    await creator.close();
    await stopServer();
    server = startServer();
    await ready();
    const reader = await browser.newContext({viewport:{width:1280,height:900}});
    const check = await reader.newPage();
    await check.goto(url);
    await check.getByText("独立检测", {exact:true}).click();
    await check.getByRole("heading",{name:"独立检测",exact:true}).waitFor();
    await check.getByRole("button", {name:"选择文件"}).waitFor();
    await check.screenshot({path:path.join(out,"workspace-detect.png")});
    const input = check.locator('[data-testid="stFileUploader"]').filter({hasText:"上传待检测文件"}).locator("input[type=file]");
    const button = check.getByRole("button", {name:"开始检测"});
    await input.setInputFiles({name:"renamed.mp4", mimeType:"video/mp4", buffer:await fs.readFile(product)});
    await button.click();
    await check.getByText("检测到水印 · 已登记").waitFor();
    const record = ["MUSIC731", "界面验收样例", "测试登记人"];
    const visible = () => check.locator("body").innerText();
    for (const term of record) await check.getByText(term, {exact:false}).first().waitFor();
    await fs.writeFile(path.join(out, "registered.txt"), await visible());
    await check.screenshot({path:path.join(out,"registered.png")});
    // Replace with the same filename to catch stale-state bugs keyed only by filename.
    await input.setInputFiles({name:"renamed.mp4", mimeType:"video/mp4", buffer:await fs.readFile(negative)});
    await check.getByText("检测到水印 · 已登记").waitFor({state:"hidden"});
    for (const term of record) assert.ok(!(await visible()).includes(term));
    await fs.writeFile(path.join(out, "replaced.txt"), await visible());
    await button.click();
    await check.getByText("未检出水印", {exact:true}).waitFor();
    for (const term of [...record,"检测到水印 · 已登记"]) assert.ok(!(await visible()).includes(term));
    await fs.writeFile(path.join(out, "negative.txt"), await visible());
    await check.screenshot({path:path.join(out,"negative.png")});
    await input.setInputFiles(wavProduct);
    await button.click();
    await check.getByText("检测到水印 · 已登记").waitFor();
    for (const term of record) await check.getByText(term, {exact:false}).first().waitFor();
    await fs.writeFile(path.join(out, "wav-registered.txt"), await visible());
    const mute = path.join(root, "samples", "无音轨对照.mp4");
    if (await fs.access(mute).then(() => true, () => false)) {
      const picker = check.waitForEvent("filechooser");
      await check.getByRole("button", {name:"选择文件"}).click();
      await (await picker).setFiles(mute);
      await check.getByText("检测到水印 · 已登记").waitFor({state:"hidden"});
      await button.click();
      await check.getByText("这个视频没有音轨。请选择带音轨的视频，或上传音频文件。", {exact:false}).waitFor();
      await fs.writeFile(path.join(out, "no-audio.txt"), await visible());
    }
    await check.setViewportSize({width:390,height:844});
    await check.screenshot({path:path.join(out,"workspace-mobile.png"),fullPage:true});
    assert.ok(await check.evaluate(() => document.querySelector('[data-testid="stMain"]').scrollWidth <= window.innerWidth));
    const bodyText = await visible();
    assert.ok(!/Browse files|Drag and drop|Limit [^\n]+ per file/.test(bodyText));
    if (process.env.LARGE_VIDEO_PATH) {
      const largeSource = path.resolve(process.env.LARGE_VIDEO_PATH);
      const inputBytes = (await fs.stat(largeSource)).size;
      assert.ok(inputBytes > 200 * 1024 * 1024);
      await check.setViewportSize({width:1280,height:900});
      await check.getByText("登记与导出", {exact:true}).first().click();
      await check.getByRole("heading", {name:"登记与导出", exact:true}).waitFor();
      await check.getByText("本机文件路径", {exact:true}).click();
      const localInput = () => check.getByRole("textbox", {name:"本机文件路径", exact:true});
      await localInput().fill('"' + largeSource + '"');
      await localInput().press("Tab");
      await check.getByLabel("版权编号", {exact:true}).fill("MUSIC732");
      await check.getByLabel("作品名", {exact:true}).fill("大视频验收样例");
      await check.getByLabel("登记持有人", {exact:true}).fill("测试登记人");
      const exportStart = Date.now();
      await check.getByRole("button", {name:"登记并导出"}).click();
      await check.getByText("MUSIC732 已登记并导出").waitFor({timeout:120000});
      const exported = (await check.getByText(/^含水印视频：/).innerText()).split("：").slice(1).join("：");
      const outputBytes = (await fs.stat(exported)).size;
      const exportMs = Date.now() - exportStart;
      assert.ok(outputBytes > 200 * 1024 * 1024);
      assert.equal(await check.getByText("下载含水印 MP4", {exact:true}).count(), 0);
      await check.screenshot({path:path.join(out,"large-export.png"),fullPage:true});

      await check.getByText("独立检测", {exact:true}).first().click();
      await check.getByRole("heading", {name:"独立检测", exact:true}).waitFor();
      await check.getByText("本机文件路径", {exact:true}).click();
      await localInput().fill(exported);
      await localInput().press("Tab");
      await button.click();
      await check.getByText("版权编号：MUSIC732", {exact:true}).waitFor();
      const pathTime = await check.getByText(/检测与查询耗时/).innerText();
      await check.screenshot({path:path.join(out,"large-path.png"),fullPage:true});

      await check.getByText("浏览器上传", {exact:true}).click();
      await check.getByText("版权编号：MUSIC732", {exact:true}).waitFor({state:"hidden"});
      const uploadLimit = await check.getByText(/单个文件不超过/).innerText();
      assert.match(uploadLimit, /1GB|1024MB/);
      const uploadStart = Date.now();
      const chooser = check.waitForEvent("filechooser");
      await check.getByRole("button", {name:"选择文件"}).click();
      await (await chooser).setFiles(exported);
      await button.click({timeout:180000});
      const uploadToClickMs = Date.now() - uploadStart;
      await check.getByText("版权编号：MUSIC732", {exact:true}).waitFor();
      const uploadTime = await check.getByText(/检测与查询耗时/).innerText();
      await check.screenshot({path:path.join(out,"large-upload.png"),fullPage:true});
      await fs.writeFile(path.join(out,"large-video.json"),
        JSON.stringify({inputBytes, outputBytes, exportMs, pathTime, uploadLimit, uploadToClickMs,
                        uploadTime, recovered:"MUSIC732", exported}, null, 2));
    }
    if (process.env.PICTURE_VIDEO_PATH || process.env.HDR_VIDEO_PATH) {
      const hdr = Boolean(process.env.HDR_VIDEO_PATH);
      const quietSource = path.resolve(process.env.HDR_VIDEO_PATH || process.env.PICTURE_VIDEO_PATH);
      const id = hdr ? "MUSIC753" : "MUSIC752";
      const text = hdr ? "青岛·高动态影像" : "青岛·校园影像";
      const title = hdr ? "HDR 画面验收" : "无声视频画面验收";
      await check.setViewportSize({width:1280,height:900});
      await check.getByText("登记与导出", {exact:true}).first().click();
      await check.getByRole("heading", {name:"登记与导出",exact:true}).waitFor();
      await check.getByText("视频画面", {exact:true}).click();
      await check.getByLabel("自定义画面水印（选填）", {exact:true}).fill(text);
      const chooser = check.waitForEvent("filechooser");
      await check.getByRole("button", {name:"选择文件"}).click();
      await (await chooser).setFiles(quietSource);
      await check.getByLabel("版权编号", {exact:true}).fill(id);
      await check.getByLabel("作品名", {exact:true}).fill(title);
      await check.getByLabel("登记持有人", {exact:true}).fill("测试登记人");
      await check.getByRole("button", {name:"登记并导出"}).click();
      await check.getByText(`${id} 已登记并导出`, {exact:true}).waitFor({timeout:120000});
      assert.equal(await check.getByText("下载含水印 WAV", {exact:true}).count(), 0);
      const download = check.waitForEvent("download");
      await check.getByText("下载含水印 MP4", {exact:true}).click();
      const marked = path.join(out,"picture.mp4");
      await (await download).saveAs(marked);
      let uploadFile = marked;
      if (!hdr) {
        uploadFile = path.join(out,"picture_without_audio.mp4");
        const ffmpeg = process.env.FFMPEG_BINARY || path.join(root,".tools/ffmpeg/bin/ffmpeg.exe");
        execFileSync(ffmpeg, ["-v","error","-nostdin","-i",marked,"-map","0:v:0","-c:v","copy","-an",uploadFile],
                     {windowsHide:true});
      }
      const pictureContext = await browser.newContext({viewport:{width:1280,height:900}});
      const detector = await pictureContext.newPage();
      await detector.goto(url);
      await detector.getByText("独立检测", {exact:true}).first().click();
      await detector.getByRole("heading", {name:"独立检测",exact:true}).waitFor();
      await detector.getByText("视频画面", {exact:true}).click();
      await detector.getByText("从视频画面读取版权编号和自定义文本，视频可以没有音轨。", {exact:true}).waitFor();
      const pictureButton = detector.getByRole("button", {name:"开始检测"});
      const uploadAndDetect = async (file, replacing = false) => {
        const pending = detector.waitForEvent("filechooser");
        await detector.getByRole("button", {name:"选择文件"}).click();
        await (await pending).setFiles(file);
        await detector.getByText(path.basename(file), {exact:true}).waitFor();
        if (replacing) {
          await detector.getByText(`版权编号：${id}`, {exact:true}).waitFor({state:"hidden"});
        }
        await pictureButton.click();
      };
      await uploadAndDetect(uploadFile);
      await detector.getByText(`版权编号：${id}`, {exact:true}).waitFor();
      await detector.getByText(`自定义画面水印：${text}`, {exact:true}).waitFor();
      await detector.getByText(`作品名：${title}`, {exact:true}).waitFor();
      await fs.writeFile(path.join(out,"picture-detected.txt"),await detector.locator("body").innerText());
      await detector.screenshot({path:path.join(out,"picture-detected.png"),fullPage:true});
      try {
        await uploadAndDetect(quietSource, true);
        await detector.getByText("未检出水印", {exact:true}).waitFor();
      } catch (error) {
        await fs.writeFile(path.join(out,"picture-negative-error.txt"),await detector.locator("body").innerText());
        throw error;
      }
      const negativeBody = await detector.locator("body").innerText();
      assert.ok(!negativeBody.includes(text));
      await fs.writeFile(path.join(out,"picture-negative.txt"),negativeBody);
      await pictureContext.close();
    }
    if (process.env.COMPRESSED_AUDIO_PATH) {
      const mp3 = path.resolve(process.env.COMPRESSED_AUDIO_PATH);
      const evidence = [];
      const selectPage = async name => {
        await check.getByText(name, {exact:true}).first().click();
        await check.getByRole("heading", {name, exact:true}).waitFor();
      };
      const setFile = async filename => {
        const chooser = check.waitForEvent("filechooser");
        await check.getByRole("button", {name:"选择文件"}).click();
        await (await chooser).setFiles(filename);
      };
      const setLocal = async filename => {
        const field = check.getByRole("textbox", {name:"本机文件路径", exact:true});
        await field.fill('"' + filename + '"');
        await field.press("Tab");
      };
      const fillRegistration = async identifier => {
        await check.getByLabel("版权编号", {exact:true}).fill(identifier);
        await check.getByLabel("作品名", {exact:true}).fill("压缩音频验收");
        await check.getByLabel("登记持有人", {exact:true}).fill("测试登记人");
        await check.getByRole("button", {name:"登记并导出"}).click();
        await check.getByText(identifier + " 已登记并导出").waitFor({timeout:90000});
      };
      const downloadFile = async (label, filename) => {
        const download = check.waitForEvent("download");
        await check.getByText(label, {exact:true}).click();
        const result = path.join(out, filename);
        await (await download).saveAs(result);
        return result;
      };

      await check.setViewportSize({width:1280,height:900});
      await selectPage("登记与导出");
      await check.getByText("支持格式：WAV、MP3、AAC、M4A、MP4。", {exact:true}).waitFor();
      await setFile(mp3);
      for (const format of ["MP3","AAC","M4A"]) {
        await check.getByRole("button", {name:format, exact:true}).click();
      }
      await fillRegistration("MUSIC761");
      await check.screenshot({path:path.join(out,"all-formats-export.png"),fullPage:true});
      const wav = await downloadFile("下载含水印 WAV", "compressed-marked.wav");
      const mp4 = await downloadFile("下载含水印 MP4", "compressed-marked.mp4");
      const audioCases = [];
      for (const suffix of ["mp3","aac","m4a"]) {
        audioCases.push(await downloadFile("下载含水印 " + suffix.toUpperCase(), "compressed-marked." + suffix));
      }
      evidence.push({case:"MP3 浏览器上传并直接导出五种格式", input:path.basename(mp3),
                     files:[wav, ...audioCases, mp4].map(file => path.basename(file))});

      await check.getByText("本机文件路径", {exact:true}).click();
      await setLocal(mp3);
      await fillRegistration("MUSIC762");
      const localVideo = (await check.getByText(/^含水印视频：/).innerText()).split("：").slice(1).join("：");
      assert.ok((await fs.stat(localVideo)).size > 0);
      evidence.push({case:"MP3 本机路径嵌入", input:path.basename(mp3), file:path.basename(localVideo)});

      await selectPage("独立检测");
      const checkResult = async (file, expected, method) => {
        await button.click({timeout:90000});
        const status = expected ? "版权编号：" + expected : "未检出水印";
        await check.getByText(status, {exact:true}).waitFor();
        const time = await check.getByText(/检测与查询耗时/).innerText();
        evidence.push({case:"直接检测", method, input:path.basename(file),
                       expected, actual:expected, time});
      };
      for (const file of [wav, mp4, ...audioCases]) {
        await setFile(file);
        await check.getByText("版权编号：MUSIC761", {exact:true}).waitFor({state:"hidden"});
        await checkResult(file, "MUSIC761", "浏览器上传");
      }
      await check.screenshot({path:path.join(out,"m4a-upload.png"), fullPage:true});
      await setFile(mp3);
      await check.getByText("版权编号：MUSIC761", {exact:true}).waitFor({state:"hidden"});
      await checkResult(mp3, null, "浏览器上传");
      await check.getByText("本机文件路径", {exact:true}).click();
      for (const file of [...audioCases, localVideo]) {
        await setLocal(file);
        const expected = file === localVideo ? "MUSIC762" : "MUSIC761";
        await checkResult(file, expected, "本机文件路径");
        if (path.extname(file) === ".aac") {
          await check.screenshot({path:path.join(out,"aac-local.png"), fullPage:true});
        }
      }
      await fs.writeFile(path.join(out,"compressed-audio.json"),JSON.stringify(evidence,null,2));
    }
    console.log("PASS", out);
  } finally {
    if (browser) await browser.close();
    await stopServer();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });

