import type { FileCondition, Step } from "./model";

const blank: FileCondition = { field: "name", op: "contains", value: "", exclude: false };
const fields = { name: "Filename", extension: "File type", size: "File size", content: "Document text" } as const;
const operators = {
  name: [
    ["contains", "Contains"], ["starts_with", "Starts with"],
    ["ends_with", "Ends with"], ["equals", "Exact name"],
  ],
  extension: [["is", "Is any of"]],
  size: [["larger", "Larger than"], ["smaller", "Smaller than"], ["at_least", "At least"], ["at_most", "At most"]],
  content: [["contains", "Contains"]],
} as const;
const examples = { name: "invoice", extension: "pdf, csv", size: "5 MB", content: "Payment due" };

export function Conditions({ node, onStep }: { node: Step; onStep: (values: Partial<Step>) => void }) {
  const groups = node.rules;

  function extendSimpleRule() {
    const group: FileCondition[] = [];
    if (node.extensions?.trim()) group.push(
      { field: "extension", op: "is", value: node.extensions, exclude: false },
    );
    if (node.filename?.trim()) group.push(
      { field: "name", op: node.name_match ?? "contains", value: node.filename, exclude: false },
    );
    onStep({ rules: [[...group, blank]], extensions: undefined, filename: undefined, name_match: undefined });
  }

  if (!groups) {
    return <>
      <label>File extensions
        <input value={node.extensions ?? ""} placeholder="pdf, csv"
          onChange={(event) => onStep({ extensions: event.target.value })} />
      </label>
      <p className="help">Separate file types with commas. Any listed type can match.</p>
      <label>Filename match
        <select value={node.name_match ?? "contains"}
          onChange={(event) => onStep({ name_match: event.target.value as Step["name_match"] })}>
          {operators.name.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </label>
      <label>Filename text
        <input value={node.filename ?? ""} placeholder="invoice"
          onChange={(event) => onStep({ filename: event.target.value })} />
      </label>
      <p className="help">If you enter both a file type and a filename rule, both must match. Filename matching ignores capitalization.</p>
      <button className="text-button" onClick={extendSimpleRule}>Add more conditions</button>
    </>;
  }

  function update(group: number, rule: number, values: Partial<FileCondition>) {
    onStep({ rules: groups!.map((rules, index) => index === group
      ? rules.map((current, item) => item === rule ? { ...current, ...values } : current)
      : rules) });
  }

  function updateGroup(group: number, rules: FileCondition[]) {
    onStep({ rules: groups!.map((current, index) => index === group ? rules : current) });
  }

  return <div className="condition-editor">
    <p className="help">A file matches if it meets every condition in any one alternative.</p>
    {groups.map((rules, index) => <div className="rule-set" key={index}>
      {index > 0 && <p className="rule-divider">OR</p>}
      <section className="rule-group" aria-label={"Alternative " + (index + 1)}>
        <header>
          <h3>Alternative {index + 1}</h3>
          {groups.length > 1 && <button className="text-button danger"
            onClick={() => onStep({ rules: groups.filter((_, item) => item !== index) })}>Remove alternative</button>}
        </header>
        {rules.map((rule, item) => <div className="rule-item" key={item}>
          {item > 0 && <p className="rule-divider">AND</p>}
          <label>Field
            <select value={rule.field} onChange={(event) => {
              const field = event.target.value as FileCondition["field"];
              update(index, item, { field, op: operators[field][0][0], value: "" });
            }}>
              {Object.entries(fields).map(([field, label]) => <option key={field} value={field}>{label}</option>)}
            </select>
          </label>
          <label>Comparison
            <select value={rule.op} onChange={(event) => update(index, item, { op: event.target.value as FileCondition["op"] })}>
              {operators[rule.field].map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          <label>Value
            <input value={rule.value} placeholder={examples[rule.field]}
              onChange={(event) => update(index, item, { value: event.target.value })} />
          </label>
          {rule.field === "content" && <p className="help document-rule-help">
            Searches text-based PDF, DOCX, and XLSX files locally. Unreadable files stay in place.
          </p>}
          <div className="rule-options">
            <label className="checkbox">
              <input type="checkbox" checked={rule.exclude}
                onChange={(event) => update(index, item, { exclude: event.target.checked })} /> Invert match
            </label>
            {rules.length > 1 && <button className="text-button danger"
              onClick={() => updateGroup(index, rules.filter((_, itemIndex) => itemIndex !== item))}>Remove condition</button>}
          </div>
        </div>)}
        <button className="text-button" disabled={rules.length >= 8}
          onClick={() => updateGroup(index, [...rules, blank])}>Add condition (AND)</button>
      </section>
    </div>)}
    <button className="add-button" disabled={groups.length >= 8}
      onClick={() => onStep({ rules: [...groups, [blank]] })}>Add alternative (OR)</button>
    <p className="help">For multiple file types, enter a list such as PDF, CSV. Use B, KB, MB, GB, or binary units such as MiB for sizes. Filename matching ignores capitalization.</p>
  </div>;
}
