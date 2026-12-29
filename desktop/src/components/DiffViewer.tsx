export interface DiffViewerProps {
  diff: string;
}

function diffLineClass(line: string): string {
  if (line.startsWith("+++") || line.startsWith("---")) {
    return "diff-line diff-line--meta";
  }
  if (line.startsWith("@@")) {
    return "diff-line diff-line--hunk";
  }
  if (line.startsWith("+")) {
    return "diff-line diff-line--add";
  }
  if (line.startsWith("-")) {
    return "diff-line diff-line--del";
  }
  return "diff-line";
}

export function DiffViewer({ diff }: DiffViewerProps) {
  const lines = diff.split(/\r?\n/);
  return (
    <div className="diff-viewer" role="region" aria-label="Unified diff preview">
      {lines.map((line, index) => (
        <div key={`${index}-${line.slice(0, 12)}`} className={diffLineClass(line)}>
          {line || " "}
        </div>
      ))}
    </div>
  );
}
