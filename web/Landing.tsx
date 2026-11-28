import { useEffect, useRef, useState } from "react";
import { ThemeButton } from "./InterfaceControls";
import type { CSSProperties } from "react";
import type { Appearance } from "./InterfaceControls";
import "./landing.css";

const demos = [
  {
    name: "Sort receipts", prompt: "Move receipt PDFs into Receipts.",
    trigger: ["Folder", "Sample files"], condition: ["Check file type", "Extension is PDF"],
    outputs: [["Move to Receipts", "2 PDFs"], ["Leave in place", "2 other files"]],
    rows: [["Coffee receipt.pdf", "Receipts"], ["Bookshop receipt.pdf", "Receipts"],
      ["Budget.csv", "Stays in place"], ["Shopping list.txt", "Stays in place"]],
  },
  {
    name: "Rename photos", prompt: "Rename photos using the prefix Trip.",
    trigger: ["Folder", "Sample photos"], condition: ["Select files", "Type is JPG or PNG"],
    outputs: [["Number the photos", "2 photos"], ["Leave in place", "1 other file"]],
    rows: [["DSC_0522.jpg", "Trip-001.jpg"], ["DSC_0523.png", "Trip-002.png"], ["Itinerary.pdf", "Stays in place"]],
  },
  {
    name: "Weekly report", prompt: "Every week, create a report of CSV files.",
    trigger: ["Schedule", "Every week"], condition: ["Select files", "Extension is CSV"],
    outputs: [["Create report", "CSV inventory"]],
    rows: [["Budget.csv", "Counted in report"], ["Expenses.csv", "Counted in report"], ["Receipt.pdf", "Stays in place"]],
  },
];

export function BrandMark() {
  return <span className="brand-icon" aria-hidden="true"><i /><i /><i /></span>;
}

const EXAMPLE_DURATION = 6500;
const sections = [
  { id: "top", label: "Overview" },
  { id: "examples", label: "Examples" },
  { id: "how-it-works", label: "How it works" },
];

function activeSection() {
  return Math.max(0, sections.findIndex(({ id }) => window.location.hash === "#" + id));
}

export function Landing(appearance: Appearance) {
  const [active, setActive] = useState(activeSection);
  const [current, setCurrent] = useState(0);
  const [cycling, setCycling] = useState(true);
  const [showPreview, setShowPreview] = useState(true);
  const diagramSection = useRef<HTMLElement>(null);
  const demo = demos[current];
  useEffect(() => {
    const sync = () => setActive(activeSection());
    window.addEventListener("hashchange", sync);
    const initial = activeSection();
    if (initial > 0) document.getElementById(sections[initial].id)?.scrollIntoView();
    return () => window.removeEventListener("hashchange", sync);
  }, []);

  useEffect(() => {
    if (!cycling || !diagramSection.current) return;
    const motion = window.matchMedia("(prefers-reduced-motion: no-preference)");
    let visible = false;
    let timer: number | undefined;
    function updateTimer() {
      window.clearInterval(timer);
      if (visible && !document.hidden && motion.matches) {
        timer = window.setInterval(() => setCurrent((index) => (index + 1) % demos.length), EXAMPLE_DURATION);
      }
    }
    const observer = new IntersectionObserver(([entry]) => {
      visible = entry.intersectionRatio >= 0.25;
      updateTimer();
    }, { threshold: 0.25 });
    observer.observe(diagramSection.current);
    motion.addEventListener("change", updateTimer);
    document.addEventListener("visibilitychange", updateTimer);
    return () => {
      window.clearInterval(timer);
      observer.disconnect();
      motion.removeEventListener("change", updateTimer);
      document.removeEventListener("visibilitychange", updateTimer);
    };
  }, [cycling]);

  return <div className="landing" id="top">
    <header className="landing-header">
      <div className="landing-shell landing-nav">
        <a className="landing-brand" href="#top"><BrandMark /> Workflow Builder</a>
        <nav className="landing-sections" aria-label="Introduction" style={{ "--active-section": active } as CSSProperties}>
          <span className="landing-nav-marker" aria-hidden="true"><span key={active} /></span>
          {sections.map(({ id, label }, index) => <a key={id} href={"#" + id}
            aria-current={active === index ? "location" : undefined}>{label}</a>)}
        </nav>
        <div className="landing-nav-actions">
          <ThemeButton {...appearance} />
          <a className="landing-link landing-header-cta" href="#/workspace">Open workspace <span aria-hidden="true">↗</span></a>
        </div>
      </div>
    </header>

    <main aria-label="Workflow Builder introduction">
      <section className="landing-shell intro">
        <div className="intro-copy">
          <p className="intro-platform"><i /> File automation for Windows</p>
          <h1>Put your files<br className="intro-break" /> in their place.</h1>
          <p className="intro-description">Describe what should happen to your files. Build a workflow you can see, preview, and run on your computer.</p>
          <div className="intro-actions">
            <a className="landing-link landing-primary" href="#/workspace/sample">Try the sample <span aria-hidden="true">↗</span></a>
            <a className="landing-link landing-secondary" href="#how-it-works">See how it works</a>
          </div>
        </div>

        <section className="intro-product" id="examples" aria-label="Workflow examples" ref={diagramSection}>
          <div className="example-window">
            <div className="example-bar">
              <h2>{demo.name}</h2>
              <div className="example-actions">
                <button type="button" className="cycle-button" aria-label={cycling ? "Pause examples" : "Resume examples"}
                  title={cycling ? "Pause examples" : "Resume examples"}
                  onClick={() => setCycling(!cycling)}>
                  <span aria-hidden="true">{cycling ? "Ⅱ" : "▶"}</span>
                </button>
                <button type="button" className="next-example"
                  onClick={() => setCurrent((index) => (index + 1) % demos.length)}>Next example</button>
                <button type="button" onClick={() => setShowPreview(!showPreview)} aria-expanded={showPreview} aria-controls="example-preview">
                  {showPreview ? "Hide preview" : "Preview files"}
                </button>
              </div>
            </div>
            <div className="example-prompt"><span aria-hidden="true">✦</span> {demo.prompt}</div>
            <div className="example-diagram" key={demo.name} role="group" aria-label="Workflow diagram">
              <div className="example-node first-node">
                <span className="example-glyph blue" aria-hidden="true">↳</span>
                <div><strong>{demo.trigger[0]}</strong><small>{demo.trigger[1]}</small></div>
              </div>
              <span className="example-wire straight-wire" aria-hidden="true" />
              <div className="example-node check-node">
                <span className="example-glyph apricot" aria-hidden="true">⑂</span>
                <div><strong>{demo.condition[0]}</strong><small>{demo.condition[1]}</small></div>
              </div>
              {demo.outputs.length > 1 ? <span className="example-wire branch-wire" aria-hidden="true"><i /><i /></span>
                : <span className="example-wire straight-wire output-wire" aria-hidden="true" />}
              <div className="example-destinations">
                {demo.outputs.map(([label, hint], index) => <div className="example-node" key={label}>
                  <span className={"example-glyph " + (index ? "blue" : "pink")} aria-hidden="true">{index ? "—" : "↗"}</span>
                  <div><strong>{label}</strong><small>{hint}</small></div>
                </div>)}
              </div>
            </div>
            <div id="example-preview" className="example-preview" hidden={!showPreview}>
              <div className="example-preview-heading"><strong>Sample preview</strong><span>{demo.rows.length} example files</span></div>
              <ul>{demo.rows.map(([file, outcome]) => <li key={file}>
                <span>{file}</span><span className={outcome === "Stays in place" ? "example-unchanged" : ""}>{outcome}</span>
              </li>)}</ul>
            </div>
          </div>
        </section>
      </section>

      <section className="landing-shell intro-steps" id="how-it-works" aria-labelledby="steps-title">
        <div className="steps-heading">
          <h2 id="steps-title">From sentence to workflow.</h2>
          <a className="landing-link landing-secondary" href="#/workspace">Open workspace</a>
        </div>
        <ol>
          <li><span aria-hidden="true">01</span><h3>Describe the job</h3><p>Choose a source folder and say which files should move, rename, or go into a report.</p></li>
          <li><span aria-hidden="true">02</span><h3>Review the preview</h3><p>See exact destinations and check possible filename typos before any files move.</p></li>
          <li><span aria-hidden="true">03</span><h3>Run it and check the result</h3><p>Inspect what happened at each step and undo eligible changes from Run history.</p></li>
        </ol>
      </section>
    </main>
    <footer className="landing-footer"><div className="landing-shell"><span>Workflow Builder</span><span>Runs on your Windows PC</span></div></footer>
  </div>;
}
