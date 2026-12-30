import { type ComponentPropsWithoutRef, isValidElement, useState } from "react";
import { Check, Copy } from "lucide-react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { copyTextToClipboard } from "../utils/format";

export interface MarkdownContentProps {
  content: string;
}

function CodeBlock({ language, code }: { language: string; code: string }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    const ok = await copyTextToClipboard(code);
    if (ok) {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    }
  };

  return (
    <div className="md-code-block">
      <div className="md-code-header">
        <span className="md-code-lang">{language || "code"}</span>
        <button
          type="button"
          className="md-code-copy"
          onClick={() => void handleCopy()}
          aria-label={copied ? "Copied code block" : "Copy code block"}
        >
          {copied ? <Check size={11} aria-hidden="true" /> : <Copy size={11} aria-hidden="true" />}
          <span>{copied ? "Copied" : "Copy"}</span>
        </button>
      </div>
      <pre className="md-code-pre">
        <code>{code}</code>
      </pre>
    </div>
  );
}

const MARKDOWN_COMPONENTS: Components = {
  a({ href, children, ...rest }: ComponentPropsWithoutRef<"a">) {
    return (
      <a href={href} target="_blank" rel="noopener noreferrer" {...rest}>
        {children}
      </a>
    );
  },
  table({ children, ...rest }: ComponentPropsWithoutRef<"table">) {
    return (
      <div className="md-table-wrap">
        <table {...rest}>{children}</table>
      </div>
    );
  },
  pre({ children }) {
    if (isValidElement<{ className?: string; children?: unknown }>(children)) {
      const className = typeof children.props.className === "string" ? children.props.className : "";
      const match = /language-([^\s]+)/.exec(className);
      const language = match ? match[1] : "";
      const rawCode = String(children.props.children ?? "").replace(/\n$/, "");
      return <CodeBlock language={language} code={rawCode} />;
    }
    return <pre className="md-code-pre">{children}</pre>;
  },
  code({ className, children, ...rest }: ComponentPropsWithoutRef<"code">) {
    return (
      <code className={className ? className : "md-inline-code"} {...rest}>
        {children}
      </code>
    );
  },
};

export function MarkdownContent({ content }: MarkdownContentProps) {
  return (
    <div className="markdown-body">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={MARKDOWN_COMPONENTS}>
        {content}
      </ReactMarkdown>
    </div>
  );
}
