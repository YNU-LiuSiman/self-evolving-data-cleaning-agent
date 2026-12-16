import React from 'react';

interface Props {
  text: string;
  streaming?: boolean;
}

/** Render inline Markdown (**bold**, `code`, *italic*) gracefully even when tokens are mid-stream. */
function renderInline(line: string): React.ReactNode[] {
  const nodes: React.ReactNode[] = [];
  // Match `code`, **bold**, or *italic* cleanly
  const re = /(`[^`\n]+`|\*\*[^*\n]+?\*\*|\*[^*\n]+?\*)/g;
  let lastIdx = 0;
  let match: RegExpExecArray | null;
  let key = 0;

  while ((match = re.exec(line)) !== null) {
    if (match.index > lastIdx) {
      nodes.push(line.slice(lastIdx, match.index));
    }
    const tok = match[0];
    if (tok.startsWith('`') && tok.endsWith('`')) {
      nodes.push(
        <code
          key={key++}
          className="px-1.5 py-0.5 mx-0.5 rounded bg-indigo-50 text-indigo-800 border border-indigo-200/70 font-mono text-[11px]"
        >
          {tok.slice(1, -1)}
        </code>
      );
    } else if (tok.startsWith('**') && tok.endsWith('**')) {
      nodes.push(
        <strong key={key++} className="font-semibold text-slate-900">
          {tok.slice(2, -2)}
        </strong>
      );
    } else if (tok.startsWith('*') && tok.endsWith('*')) {
      nodes.push(
        <em key={key++} className="italic text-slate-700">
          {tok.slice(1, -1)}
        </em>
      );
    }
    lastIdx = re.lastIndex;
  }
  if (lastIdx < line.length) {
    nodes.push(line.slice(lastIdx));
  }
  return nodes;
}

/** Lightweight zero-dependency Markdown renderer tailored for live streaming CoT reasoning. */
export const StreamingMarkdown: React.FC<Props> = ({ text, streaming = false }) => {
  const lines = text.replace(/\r\n/g, '\n').split('\n');
  const blocks: React.ReactNode[] = [];
  let i = 0;
  let key = 0;

  while (i < lines.length) {
    const raw = lines[i];
    const trimmed = raw.trim();

    // Fenced code block (``` ... ```), supports unclosed tail while streaming
    if (trimmed.startsWith('```')) {
      const lang = trimmed.slice(3).trim();
      const codeLines: string[] = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith('```')) {
        codeLines.push(lines[i]);
        i++;
      }
      if (i < lines.length && lines[i].trim().startsWith('```')) i++;
      blocks.push(
        <div key={key++} className="my-1.5 rounded-lg bg-slate-900 text-slate-100 px-3 py-2 font-mono text-[11px] overflow-x-auto">
          {lang && <div className="text-[9.5px] uppercase text-slate-400 mb-1">{lang}</div>}
          <pre className="whitespace-pre-wrap break-all">{codeLines.join('\n')}</pre>
        </div>
      );
      continue;
    }

    if (!trimmed) {
      blocks.push(<div key={key++} className="h-1.5" />);
      i++;
      continue;
    }

    // Headings (# / ## / ### / ####)
    const hMatch = trimmed.match(/^(#{1,4})\s+(.*)$/);
    if (hMatch) {
      const level = hMatch[1].length;
      blocks.push(
        <div
          key={key++}
          className={`font-bold text-indigo-950 mt-2 mb-1 ${
            level <= 2 ? 'text-[13px]' : 'text-[12px]'
          }`}
        >
          {renderInline(hMatch[2])}
        </div>
      );
      i++;
      continue;
    }

    // Blockquote (> ...)
    if (trimmed.startsWith('>')) {
      blocks.push(
        <div
          key={key++}
          className="pl-2.5 border-l-2 border-indigo-300 text-slate-600 italic my-1 text-[11.5px]"
        >
          {renderInline(trimmed.replace(/^>\s?/, ''))}
        </div>
      );
      i++;
      continue;
    }

    // Numbered list item (1. ...)
    const olMatch = raw.match(/^(\s*)(\d+)[.)]\s+(.*)$/);
    if (olMatch) {
      const indent = Math.min(3, Math.floor(olMatch[1].length / 2));
      blocks.push(
        <div key={key++} className="flex items-start gap-2 my-0.5" style={{ paddingLeft: `${indent * 14}px` }}>
          <span className="shrink-0 min-w-[18px] h-[18px] mt-0.5 rounded-full bg-indigo-100 text-indigo-700 font-mono text-[10px] font-bold flex items-center justify-center">
            {olMatch[2]}
          </span>
          <div className="flex-1 text-slate-700 leading-relaxed">{renderInline(olMatch[3])}</div>
        </div>
      );
      i++;
      continue;
    }

    // Bullet list item (- ... / * ...)
    const ulMatch = raw.match(/^(\s*)[-*•]\s+(.*)$/);
    if (ulMatch) {
      const indent = Math.min(3, Math.floor(ulMatch[1].length / 2));
      blocks.push(
        <div key={key++} className="flex items-start gap-2 my-0.5" style={{ paddingLeft: `${indent * 14 + 4}px` }}>
          <span className="shrink-0 w-1.5 h-1.5 rounded-full bg-indigo-400 mt-2" />
          <div className="flex-1 text-slate-700 leading-relaxed">{renderInline(ulMatch[2])}</div>
        </div>
      );
      i++;
      continue;
    }

    // Standard paragraph line
    blocks.push(
      <p key={key++} className="text-slate-700 leading-relaxed my-0.5">
        {renderInline(raw)}
      </p>
    );
    i++;
  }

  return (
    <div className="font-sans text-[12px] space-y-0.5">
      {blocks}
      {streaming && <span className="inline-block w-1.5 h-3.5 bg-indigo-600 ml-1 animate-pulse align-middle rounded-xs" />}
    </div>
  );
};
