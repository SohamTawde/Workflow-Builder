import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { spawn } from "node:child_process";
import type { ChildProcess } from "node:child_process";
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const source = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const captureDirectory = process.env.WORKFLOW_CAPTURE_DIR;
let app: ChildProcess | undefined;
let data: string;
let url: string;

test.beforeEach(async () => {
  data = await mkdtemp(join(source, ".browser-test-"));
  url = await new Promise((resolveUrl, reject) => {
    app = spawn(process.env.WORKFLOW_TEST_PYTHON || "python",
      ["-B", "-u", join(source, "server.py"), "--port", "0", "--data-dir", data],
      { cwd: source, windowsHide: true });
    let output = "";
    const deadline = setTimeout(() => reject(new Error("The local server did not start. " + output)), 10000);
    app.on("error", (error) => { clearTimeout(deadline); reject(error); });
    app.on("exit", (code) => { clearTimeout(deadline); reject(new Error("Server exited " + code + ". " + output)); });
    app.stderr?.on("data", (chunk) => { output += chunk; });
    app.stdout?.on("data", (chunk) => {
      output += chunk;
      const address = output.match(/http:\/\/127\.0\.0\.1:\d+/)?.[0];
      if (address) { clearTimeout(deadline); resolveUrl(address); }
    });
  });
});

test.afterEach(async () => {
  if (app && app.exitCode === null && app.signalCode === null) {
    const exit = new Promise<void>((resolveExit) => app?.once("exit", () => resolveExit()));
    app.kill();
    await exit;
  }
  app = undefined;
  if (data) await rm(data, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
});

async function capture(page: Page, name: string) {
  if (!captureDirectory) return;
  await mkdir(captureDirectory, { recursive: true });
  await page.screenshot({ path: join(captureDirectory, name), animations: "disabled" });
}

test("keyboard can inspect the branching demo, run it, and undo it from history", async ({ page }) => {
  await page.goto(url + "/#/workspace/editor");
  await expect(page.getByRole("textbox", { name: "Workflow name" })).toHaveValue("File PDF receipts");
  const condition = page.locator('.react-flow__node[aria-label="If / Else"]');
  await condition.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "If / Else" })).toBeVisible();
  await page.getByRole("button", { name: "Preview run" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.locator(".branch-card.yes")).toContainText("Coffee receipt.pdf");
  await expect(page.locator(".branch-card.no")).toContainText("Budget.csv");
  await capture(page, "preview.png");
  await page.getByRole("button", { name: "Run and apply changes" }).click();
  await expect(page.locator(".canvas-label .status")).toHaveText("Completed");
  const folder = join(data, "Receipt sample files");
  expect((await readFile(join(folder, "Receipts", "Coffee receipt.pdf"), "utf8")).startsWith("%PDF-")).toBeTruthy();
  expect(await readFile(join(folder, "Budget.csv"), "utf8")).toContain("books");
  await capture(page, "completed.png");
  await page.getByRole("button", { name: /Run history/ }).click();
  await page.locator(".run-row").filter({ hasText: "File PDF receipts" }).click();
  await page.getByRole("button", { name: "Undo file moves" }).click();
  const dialog = page.getByRole("dialog", { name: "Review undo" });
  await expect(dialog).toContainText("Coffee receipt.pdf");
  await capture(page, "recovery.png");
  await dialog.getByRole("button", { name: "Restore files" }).click();
  await expect(page.locator(".workspace-header")).toContainText("Moves undone");
  expect((await readFile(join(folder, "Coffee receipt.pdf"), "utf8")).startsWith("%PDF-")).toBeTruthy();
  await capture(page, "restored.png");
});

test("weekly template exports CSV and imports a portable workflow with the schedule paused", async ({ page }) => {
  await page.goto(url + "/#/workspace/editor");
  await page.getByRole("button", { name: "Templates", exact: true }).focus();
  await page.keyboard.press("Enter");
  const picker = page.getByRole("dialog", { name: "Workflow templates" });
  await expect(picker).toBeVisible();
  await picker.getByRole("button", { name: /Weekly folder report/ }).click();
  await expect(page.getByRole("textbox", { name: "Source folder" })).toBeEmpty();
  await page.getByRole("button", { name: "Use sample folder" }).click();
  await page.getByRole("button", { name: "Publish", exact: true }).click();
  await expect(page.getByRole("status").filter({ hasText: "Workflow published" })).toBeVisible();
  await page.getByRole("button", { name: "Preview run" }).click();
  await page.getByRole("button", { name: "Run workflow", exact: true }).click();
  await expect(page.locator(".canvas-label .status")).toHaveText("Completed");
  await page.locator(".flow-node.report").click();
  const [csv] = await Promise.all([
    page.waitForEvent("download"), page.getByRole("button", { name: "Download CSV" }).click(),
  ]);
  const rows = await readFile((await csv.path())!, "utf8");
  expect(csv.suggestedFilename()).toBe("Weekly inventory.csv");
  expect(rows).toContain("Extension,Count");
  expect(rows).toContain('".pdf",2');

  const [exported] = await Promise.all([
    page.waitForEvent("download"), page.getByRole("button", { name: "Export JSON" }).click(),
  ]);
  const payload = await readFile((await exported.path())!);
  const manifest = JSON.parse(payload.toString());
  expect(manifest.workflow).not.toHaveProperty("folder");
  expect(manifest.workflow).not.toHaveProperty("enabled");
  await page.locator('input[type="file"]').setInputFiles({
    name: "weekly.workflow.json", mimeType: "application/json", buffer: payload,
  });
  await expect(page.getByRole("textbox", { name: "Source folder" })).toBeEmpty();
  await expect(page.getByRole("checkbox", { name: "Enable schedule" })).not.toBeChecked();
});

test("published folder template watches stable arrivals and leaves the baseline alone", async ({ page }) => {
  await page.goto(url + "/#/workspace/editor");
  await page.getByRole("button", { name: "Templates", exact: true }).click();
  await page.getByRole("button", { name: /Sort Downloads/ }).click();
  await page.getByRole("button", { name: "Use sample folder" }).click();
  await page.getByRole("checkbox", { name: "Enable folder watcher" }).check();
  await page.getByRole("button", { name: "Publish", exact: true }).click();
  await expect(page.locator(".workspace-header")).toContainText("Watching folder");
  const folder = join(data, "Receipt sample files");
  await writeFile(join(folder, "New arrival.txt"), "sample arrival");
  const target = join(folder, "Sorted files", "Documents", "New arrival.txt");
  await expect.poll(async () => readFile(target, "utf8").catch(() => ""), { timeout: 16000 }).toBe("sample arrival");
  expect(await readFile(join(folder, "Budget.csv"), "utf8")).toContain("books");
  await page.getByRole("button", { name: /Run history/ }).click();
  await expect(page.locator(".run-row").filter({ hasText: "Sort Downloads" })).toContainText("Folder arrival");
});

test("batch rename previews numbered names and restores the originals", async ({ page }) => {
  await page.goto(url + "/#/workspace/editor");
  await page.getByRole("button", { name: "New workflow" }).click();
  await page.getByRole("button", { name: "Use sample folder" }).click();
  await page.getByRole("button", { name: "Add step" }).click();
  await page.getByRole("textbox", { name: "Search actions" }).fill("rename");
  await page.getByRole("button", { name: /Batch rename/ }).click();
  await page.getByRole("textbox", { name: "Filename prefix" }).fill("Receipt");
  await page.getByRole("button", { name: "Preview run" }).click();
  await expect(page.locator(".move-list")).toContainText("Receipt-001.pdf");
  await page.getByRole("button", { name: "Run and rename files" }).click();
  await expect(page.locator(".canvas-label .status")).toHaveText("Completed");
  const folder = join(data, "Receipt sample files");
  expect((await readFile(join(folder, "Receipt-001.pdf"), "utf8")).startsWith("%PDF-")).toBeTruthy();
  await page.locator(".flow-node.rename").click();
  await expect(page.getByText("Files renamed", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: "Undo file changes" }).click();
  await page.getByRole("button", { name: "Restore files" }).click();
  await expect(page.locator(".canvas-label .status")).toHaveText("Moves undone");
  expect((await readFile(join(folder, "Bookshop receipt.pdf"), "utf8")).startsWith("%PDF-")).toBeTruthy();
});

test("a typed request creates an editable filename rule and moves only the matching PDF", async ({ page }) => {
  await page.goto(url + "/#/workspace/editor");
  await page.getByRole("button", { name: "Describe a workflow" }).click();
  const dialog = page.getByRole("dialog", { name: "Describe a workflow" });
  await dialog.getByRole("textbox", { name: "What do you want to do?" })
    .fill('Move PDFs with "coffee" in the name into "Coffee invoices"');
  await capture(page, "describe.png");
  await dialog.getByRole("button", { name: "Build draft" }).click();
  await expect(page.getByRole("textbox", { name: "Workflow name" })).toHaveValue("File into Coffee invoices");
  await expect(page.getByRole("textbox", { name: "Source folder" })).toBeEmpty();
  await page.getByRole("button", { name: "Use sample folder" }).click();
  await page.locator(".flow-node.condition").click();
  await expect(page.getByRole("textbox", { name: "Filename text" })).toHaveValue("coffee");
  await expect(page.getByRole("textbox", { name: "File extensions" })).toHaveValue("pdf");
  await page.getByRole("button", { name: "Preview run" }).click();
  await expect(page.locator(".branch-card.yes")).toContainText("Coffee receipt.pdf");
  await expect(page.locator(".branch-card.no")).toContainText("Bookshop receipt.pdf");
  await expect(page.locator(".move-list")).toHaveCount(1);
  await page.getByRole("button", { name: "Run and apply changes" }).click();
  await expect(page.locator(".canvas-label .status")).toHaveText("Completed");
  const folder = join(data, "Receipt sample files");
  expect((await readFile(join(folder, "Coffee invoices", "Coffee receipt.pdf"), "utf8")).startsWith("%PDF-"))
    .toBeTruthy();
  expect((await readFile(join(folder, "Bookshop receipt.pdf"), "utf8")).startsWith("%PDF-")).toBeTruthy();
});

test("the speech transcription stays in the box until the user builds a draft", async ({ page }) => {
  await page.addInitScript(() => {
    class TestSpeechRecognition {
      onresult?: (event: { results: { transcript: string }[][] }) => void;
      onend?: () => void;
      start() {
        setTimeout(() => {
          this.onresult?.({ results: [[{ transcript: "Group files that start with IMG into Photos" }]] });
          this.onend?.();
        }, 30);
      }
      abort() {}
      stop() {}
    }
    Object.defineProperty(window, "SpeechRecognition", { configurable: true, value: TestSpeechRecognition });
  });
  await page.goto(url + "/#/workspace/editor");
  await page.getByRole("button", { name: "Describe a workflow" }).click();
  await page.getByRole("button", { name: "Use microphone" }).click();
  await expect(page.getByRole("textbox", { name: "What do you want to do?" }))
    .toHaveValue("Group files that start with IMG into Photos");
  await expect(page.getByRole("status").filter({ hasText: "Review the transcription" })).toBeVisible();
  await page.getByRole("button", { name: "Build draft" }).click();
  await expect(page.getByRole("textbox", { name: "Workflow name" })).toHaveValue("File into Photos");
  await page.locator(".flow-node.condition").click();
  await expect(page.getByRole("combobox", { name: "Filename match" })).toHaveValue("starts_with");
  await expect(page.getByRole("textbox", { name: "Filename text" })).toHaveValue("IMG");
});

test("compound requests support multiple types, exclusions, and an editable OR alternative", async ({ page }) => {
  const folder = join(data, "Receipt sample files");
  for (const name of ["invoice.csv", "draft invoice.pdf", "invoice.txt", "signed-final.txt"]) {
    await writeFile(join(folder, name), "sample");
  }
  await page.goto(url + "/#/workspace/editor");
  await page.getByRole("button", { name: "Describe a workflow" }).click();
  const dialog = page.getByRole("dialog", { name: "Describe a workflow" });
  await dialog.getByRole("textbox", { name: "What do you want to do?" })
    .fill("Move PDFs or CSVs with (invoice or receipt) and not draft into Billing");
  await dialog.getByRole("button", { name: "Build draft" }).click();
  await page.getByRole("button", { name: "Use sample folder" }).click();
  await page.getByRole("button", { name: "Preview run" }).click();
  await expect(page.locator(".branch-card.yes h3")).toContainText("3");
  await expect(page.locator(".branch-card.yes")).toContainText("invoice.csv");
  await expect(page.locator(".branch-card.no")).toContainText("draft invoice.pdf");
  await expect(page.locator(".branch-card.no")).toContainText("invoice.txt");

  await page.getByRole("tab", { name: "Settings", exact: true }).click();
  await expect(page.getByRole("region", { name: "Alternative 1" })).toBeVisible();
  await page.getByRole("button", { name: "Add alternative (OR)" }).click();
  const added = page.getByRole("region", { name: "Alternative 3" });
  await added.getByRole("combobox", { name: "Comparison" }).selectOption("equals");
  await added.getByRole("textbox", { name: "Value" }).fill("signed-final");
  await capture(page, "compound-settings.png");
  await page.getByRole("button", { name: "Preview run" }).click();
  await expect(page.locator(".branch-card.yes h3")).toContainText("4");
  await expect(page.locator(".branch-card.yes")).toContainText("signed-final.txt");
  await page.getByRole("button", { name: "Run and apply changes" }).click();
  await expect(page.locator(".canvas-label .status")).toHaveText("Completed");
  expect(await readFile(join(folder, "Billing", "signed-final.txt"), "utf8")).toBe("sample");
  expect(await readFile(join(folder, "draft invoice.pdf"), "utf8")).toBe("sample");
});

test("multiple destinations and typo suggestions honor the reviewed choices", async ({ page }) => {
  const folder = join(data, "Receipt sample files");
  for (const name of ["Milind.pdf", "Vicky.docx", "Milind Vicky.pdf", "Viky.pdf", "Vikcy.pdf", "Viky.txt"]) {
    await writeFile(join(folder, name), "sample");
  }
  await page.goto(url + "/#/workspace/editor");
  await page.getByRole("button", { name: "Describe a workflow" }).click();
  const dialog = page.getByRole("dialog", { name: "Describe a workflow" });
  await dialog.getByRole("textbox", { name: "What do you want to do?" }).fill(
    "Move PDFs with Milind into Milind; move PDFs or Word files with Vicky into Vicky",
  );
  await dialog.getByRole("button", { name: "Build draft" }).click();
  await page.getByRole("button", { name: "Use sample folder" }).click();
  await page.getByRole("button", { name: "Preview run" }).click();
  const review = page.getByRole("region", { name: "Review file matches" });
  await expect(review.getByRole("combobox", { name: "Milind Vicky.pdf", exact: true })).toHaveValue("move-1");
  await expect(review.getByRole("combobox", { name: "Viky.pdf", exact: true })).toHaveValue("");
  await expect(review.getByRole("combobox", { name: "Viky.txt", exact: true })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Changes by destination" })).toBeVisible();
  await review.getByRole("combobox", { name: "Milind Vicky.pdf", exact: true }).selectOption("move-2");
  await expect(review.getByRole("combobox", { name: "Milind Vicky.pdf", exact: true })).toHaveValue("move-2");
  await review.getByRole("combobox", { name: "Viky.pdf", exact: true }).selectOption("move-2");
  await expect(review.getByRole("combobox", { name: "Viky.pdf", exact: true })).toHaveValue("move-2");
  await capture(page, "route-review.png");
  await page.getByRole("button", { name: "Run and apply changes" }).click();
  await expect(page.locator(".canvas-label .status")).toHaveText("Completed");
  expect(await readFile(join(folder, "Vicky", "Milind Vicky.pdf"), "utf8")).toBe("sample");
  expect(await readFile(join(folder, "Vicky", "Viky.pdf"), "utf8")).toBe("sample");
  expect(await readFile(join(folder, "Vikcy.pdf"), "utf8")).toBe("sample");
  expect(await readFile(join(folder, "Viky.txt"), "utf8")).toBe("sample");
});

test("the welcome examples cycle automatically and lead to the live sample and library", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.clock.install();
  await page.goto(url);
  await expect(page.getByRole("heading", { name: "Put your files in their place." })).toBeVisible();
  await expect(page.locator("#example-preview")).toContainText("Coffee receipt.pdf");
  await capture(page, "welcome.png");
  await expect(page.getByRole("tablist")).toHaveCount(0);
  const examples = page.getByRole("region", { name: "Workflow examples" });
  await expect(examples.getByRole("heading", { name: "Rename photos" })).toBeVisible();
  await page.getByRole("button", { name: "Pause examples" }).click();
  const resume = page.getByRole("button", { name: "Resume examples" });
  await expect(resume).toBeFocused();
  await page.clock.fastForward(7000);
  await expect(page.locator("#example-preview")).toContainText("Trip-001.jpg");
  await page.getByRole("button", { name: "Hide preview" }).click();
  await expect(page.locator("#example-preview")).toBeHidden();
  await page.getByRole("button", { name: "Preview files" }).click();
  await expect(page.locator("#example-preview")).toBeVisible();
  const diagram = page.getByRole("group", { name: "Workflow diagram" });
  await expect(diagram).toContainText("Number the photos");
  await expect(diagram.locator(".check-node")).toHaveCSS("animation-name", "show-step");
  await resume.click();
  await expect(examples.getByRole("heading", { name: "Weekly report" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Pause examples" })).toBeFocused();
  await page.clock.fastForward(6500);
  await expect(examples.getByRole("heading", { name: "Sort receipts" })).toBeVisible();

  await page.getByRole("link", { name: "Open workspace", exact: true }).first().click();
  await expect(page.getByRole("heading", { name: "Workflows", exact: true })).toBeVisible();
  const search = page.getByRole("textbox", { name: "Search workflows" });
  await expect(search).toBeVisible();
  await capture(page, "workspace-library.png");
  await search.fill("receipts");
  const library = page.getByRole("region", { name: "Workflow library" });
  await expect(library.getByRole("button", { name: "File PDF receipts" })).toBeVisible();
  await expect(library.getByRole("button", { name: "Organize sample files" })).toHaveCount(0);
  await library.getByRole("button", { name: "File PDF receipts" }).click();
  await expect(page.getByRole("textbox", { name: "Workflow name" })).toHaveValue("File PDF receipts");
  await expect(page.locator(".flow-node.condition")).toBeVisible();
  await capture(page, "workspace-editor.png");
  await page.getByRole("link", { name: "Workflow Builder home" }).click();
  await page.getByRole("link", { name: "Try the sample" }).click();
  await expect(page.getByRole("textbox", { name: "Workflow name" })).toHaveValue("File PDF receipts");
  await page.getByRole("button", { name: "Preview run" }).click();
  await expect(page.locator(".branch-card.yes")).toContainText("Coffee receipt.pdf");
  await capture(page, "workspace-preview.png");
});

test("the welcome page fits a narrow window", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(url);
  await expect(page.getByRole("link", { name: "Try the sample" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Sort receipts" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
  await capture(page, "welcome-mobile.png");
  await page.setViewportSize({ width: 320, height: 844 });
  const navigation = page.getByRole("navigation", { name: "Introduction" });
  await expect(navigation.getByRole("link", { name: "Examples" })).toBeVisible();
  await navigation.getByRole("link", { name: "Examples" }).click();
  await expect(navigation.getByRole("link", { name: "Examples" })).toHaveAttribute("aria-current", "location");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
});

test("the section highlight follows the links, browser history, and motion preferences", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.goto(url);
  const navigation = page.getByRole("navigation", { name: "Introduction" });
  const overview = navigation.getByRole("link", { name: "Overview" });
  const examples = navigation.getByRole("link", { name: "Examples" });
  const instructions = navigation.getByRole("link", { name: "How it works" });
  const highlight = navigation.locator(".landing-nav-marker");
  await expect(overview).toHaveAttribute("aria-current", "location");
  await expect(highlight).toHaveCSS("transition-duration", "0.47s");
  await examples.press("Enter");
  await expect(page).toHaveURL(/#examples$/);
  await expect(examples).toHaveAttribute("aria-current", "location");
  await expect(highlight.locator("span")).toHaveCSS("animation-name", "nav-stretch");
  await instructions.click();
  await expect(instructions).toHaveAttribute("aria-current", "location");
  await expect.poll(async () => {
    const marker = await highlight.boundingBox();
    const link = await instructions.boundingBox();
    return marker && link ? Math.abs(marker.x - link.x) : Infinity;
  }).toBeLessThan(1);
  await page.goBack();
  await expect(examples).toHaveAttribute("aria-current", "location");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.reload();
  await expect(examples).toHaveAttribute("aria-current", "location");
  await expect(highlight).toHaveCSS("transition-duration", "0s");
  await expect(highlight.locator("span")).toHaveCSS("animation-name", "none");
});

test("appearance persists across workspace screens and motion follows browser preferences", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
  await page.goto(url);
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await expect(page.locator(".first-node")).toHaveCSS("animation-name", "none");
  await expect(page.getByRole("button", { name: "Pause examples" })).toBeHidden();
  await page.getByRole("button", { name: "Next example" }).click();
  await expect(page.getByRole("heading", { name: "Rename photos" })).toBeVisible();
  await expect(page.locator(".first-node")).toHaveCSS("animation-name", "none");
  await page.getByRole("button", { name: "Switch to dark mode" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await capture(page, "welcome-dark.png");
  await page.getByRole("link", { name: "Try the sample" }).click();
  await expect(page.getByRole("button", { name: "Switch to light mode" })).toBeVisible();
  const settings = page.getByRole("tab", { name: "Settings" });
  await expect(page.getByRole("tab", { name: "Run data" })).toBeDisabled();
  await settings.press("ArrowRight");
  await expect(settings).toHaveAttribute("aria-selected", "true");
  await page.getByRole("button", { name: "Preview run" }).click();
  const dataTab = page.getByRole("tab", { name: "Run data" });
  await expect(dataTab).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("tabpanel", { name: "Run data" })).toContainText("Coffee receipt.pdf");
  await capture(page, "workspace-dark.png");
  await dataTab.press("Home");
  await expect(settings).toBeFocused();
  await expect(page.getByRole("tabpanel", { name: "Settings" })).toBeVisible();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.getByRole("button", { name: "Switch to light mode" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
});

test("a step test explains its results and published versions restore as drafts", async ({ page }) => {
  await page.goto(url + "/#/workspace/editor");
  await page.locator(".flow-node.condition").click();
  await page.getByRole("button", { name: "Test step" }).click();
  const testStep = page.getByRole("dialog", { name: "Test step" });
  await expect(testStep.locator(".match-reasons")).toContainText('File type is any of "pdf"');
  await testStep.getByRole("textbox", { name: "Find a file" }).fill("Budget");
  await testStep.getByRole("button", { name: "Filter results" }).click();
  await expect(testStep.locator(".match-reasons li")).toHaveCount(1);
  await expect(testStep.locator(".match-reasons")).toContainText("Did not match");
  expect(await readFile(join(data, "Receipt sample files", "Coffee receipt.pdf"), "utf8")).toContain("%PDF-");
  await testStep.getByRole("button", { name: "Close" }).click();
  const name = page.getByRole("textbox", { name: "Workflow name" });
  await name.fill("Published rename for comparison");
  await page.getByRole("button", { name: "Publish", exact: true }).click();
  await expect(page.getByText("Workflow published.")).toBeVisible();
  await page.getByRole("button", { name: "Versions", exact: true }).click();
  const versions = page.getByRole("dialog", { name: "Workflow versions" });
  await expect(versions.locator(".version-comparison")).toContainText("Published rename for comparison");
  await capture(page, "workflow-versions.png");
  await versions.getByRole("button", { name: "Restore as draft" }).click();
  await expect(name).toHaveValue("File PDF receipts");
  await expect(page.getByText("Unpublished draft", { exact: true })).toBeVisible();
  const saved = await (await page.request.get(url + "/api/state")).json();
  expect(saved.workflows.some((workflow: { name: string }) => workflow.name === "Published rename for comparison")).toBeTruthy();
});

test("exact duplicates pass only approved copies into the move step", async ({ page }) => {
  const folder = join(data, "Copy review");
  await mkdir(folder);
  await writeFile(join(folder, "Ledger archive.txt"), "same text");
  await writeFile(join(folder, "Ledger original.txt"), "same text");
  await writeFile(join(folder, "Other.txt"), "different");
  const response = await page.request.post(url + "/api/save", {
    headers: { "X-Workflow-Editor": "1" },
    data: { name: "Review copies", folder, trigger: "manual", graph: { version: 1, nodes: [
      { id: "start", type: "trigger", x: 0, y: 0 },
      { id: "copy", type: "duplicates", x: 270, y: 0 },
      { id: "move", type: "move", x: 540, y: 0, destination: "Reviewed copies" },
    ], edges: [
      { source: "start", target: "copy", port: "next" },
      { source: "copy", target: "move", port: "next" },
    ] } },
  });
  expect(response.ok()).toBeTruthy();
  await page.goto(url + "/#/workspace");
  await page.getByRole("button", { name: "Review copies" }).click();
  await page.getByRole("button", { name: "Preview run" }).click();
  await expect(page.getByRole("button", { name: "Run workflow", exact: true })).toBeVisible();
  await page.getByLabel("Keep this file").selectOption("Ledger original.txt");
  await expect(page.getByText("Keeping Ledger original.txt. Other copies pass to the next step.")).toBeVisible();
  await capture(page, "duplicate-review.png");
  await page.getByRole("button", { name: "Run and apply changes" }).click();
  await expect(page.locator(".canvas-label .status")).toHaveText("Completed");
  expect(await readFile(join(folder, "Ledger original.txt"), "utf8")).toBe("same text");
  expect(await readFile(join(folder, "Reviewed copies", "Ledger archive.txt"), "utf8")).toBe("same text");
});
