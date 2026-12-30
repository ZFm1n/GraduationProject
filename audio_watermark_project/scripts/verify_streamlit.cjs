/* Run with Node, Playwright and EDGE_BINARY. Browser and server live only for this test. */
const { chromium } = require("playwright");
const { spawn } = require("node:child_process");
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
  const server = spawn(path.join(root, ".venv/Scripts/python.exe"),
    ["-m", "streamlit", "run", "app.py", "--server.address", "127.0.0.1",
      "--server.port", String(port), "--server.headless", "true"],
    { cwd: root, windowsHide: true, stdio: ["ignore","inherit","inherit"],
      env: { ...process.env, WATERMARK_REGISTRY_DB: path.join(out, "registry.sqlite3") } });
  let browser;
  try {
    for (let i = 0; i < 100; i++) {
      if (await fetch(url + "/_stcore/health").then(r => r.ok).catch(() => false)) break;
      await new Promise(resolve => setTimeout(resolve, 250));
    }
    browser = await chromium.launch({ executablePath: process.env.EDGE_BINARY, headless: true });
    const creator = await browser.newContext();
    const page = await creator.newPage();
    const negative = path.join(root, "results/stage4_aac/20261229_174004_931841/example/negative/export.mp4");
    await page.goto(url);
    const choice = page.waitForEvent("filechooser");
    await page.getByRole("button",{name:"Browse files"}).click();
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
    await creator.close();
    const reader = await browser.newContext();
    const check = await reader.newPage();
    await check.goto(url);
    await check.getByText("独立检测", {exact:true}).click();
    await check.getByRole("heading",{name:"独立检测",exact:true}).waitFor();
    const input = check.locator('[data-testid="stFileUploader"]').filter({hasText:"上传待检测文件"}).locator("input[type=file]");
    const button = check.getByRole("button", {name:"开始检测"});
    await input.setInputFiles({name:"export.mp4", mimeType:"video/mp4", buffer:await fs.readFile(product)});
    await button.click();
    await check.getByText("检测到水印 · 已登记").waitFor();
    const record = ["MUSIC731", "界面验收样例", "测试登记人"];
    const visible = () => check.locator("body").innerText();
    for (const term of record) await check.getByText(term, {exact:false}).first().waitFor();
    await fs.writeFile(path.join(out, "registered.txt"), await visible());
    await check.screenshot({path:path.join(out,"registered.png")});
    // Replace with the same filename to catch stale-state bugs keyed only by filename.
    await input.setInputFiles({name:"export.mp4", mimeType:"video/mp4", buffer:await fs.readFile(negative)});
    await check.getByText("检测到水印 · 已登记").waitFor({state:"hidden"});
    for (const term of record) assert.ok(!(await visible()).includes(term));
    await fs.writeFile(path.join(out, "replaced.txt"), await visible());
    await button.click();
    await check.getByText("未检出水印", {exact:true}).waitFor();
    for (const term of [...record,"检测到水印 · 已登记"]) assert.ok(!(await visible()).includes(term));
    await fs.writeFile(path.join(out, "negative.txt"), await visible());
    await check.screenshot({path:path.join(out,"negative.png")});
    console.log("PASS", out);
  } finally {
    if (browser) await browser.close();
    server.kill();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });

