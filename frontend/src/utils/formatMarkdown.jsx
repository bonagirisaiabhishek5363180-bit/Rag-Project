import React from 'react';

export function renderFormattedContent(text) {
  if (!text) return null;

  // Split by code blocks first
  const parts = text.split(/(```[\s\S]*?```)/g);

  return parts.map((part, pIdx) => {
    if (part.startsWith('```') && part.endsWith('```')) {
      const firstLineEnd = part.indexOf('\n');
      const lang = firstLineEnd > 3 ? part.slice(3, firstLineEnd).trim() : '';
      const code = firstLineEnd !== -1 ? part.slice(firstLineEnd + 1, -3) : part.slice(3, -3);
      return (
        <pre key={pIdx} className="formatted-code-block">
          {lang && <span className="code-lang-tag">{lang}</span>}
          <code>{code}</code>
        </pre>
      );
    }

    // Process paragraphs and lists
    const lines = part.split('\n');
    return (
      <div key={pIdx} className="formatted-text-block">
        {lines.map((line, lIdx) => {
          if (!line.trim()) {
            return <div key={lIdx} className="paragraph-spacer" />;
          }

          // Bullet point
          if (line.match(/^[-*•]\s+/)) {
            const content = line.replace(/^[-*•]\s+/, '');
            return (
              <div key={lIdx} className="list-item bullet">
                <span className="bullet-dot">•</span>
                <span>{renderInlineStyles(content)}</span>
              </div>
            );
          }

          // Numbered list
          const numMatch = line.match(/^(\d+)\.\s+/);
          if (numMatch) {
            const content = line.replace(/^\d+\.\s+/, '');
            return (
              <div key={lIdx} className="list-item numbered">
                <span className="list-num">{numMatch[1]}.</span>
                <span>{renderInlineStyles(content)}</span>
              </div>
            );
          }

          // Subheader
          if (line.startsWith('### ')) {
            return <h4 key={lIdx} className="msg-h4">{renderInlineStyles(line.slice(4))}</h4>;
          }
          if (line.startsWith('## ')) {
            return <h3 key={lIdx} className="msg-h3">{renderInlineStyles(line.slice(3))}</h3>;
          }

          return <p key={lIdx} className="msg-p">{renderInlineStyles(line)}</p>;
        })}
      </div>
    );
  });
}

function renderInlineStyles(str) {
  if (!str) return null;
  // Parse inline `code` and **bold**
  const tokens = str.split(/(`[^`]+`|\*\*[^*]+\*\*)/g);
  return tokens.map((token, idx) => {
    if (token.startsWith('`') && token.endsWith('`')) {
      return <code key={idx} className="inline-code">{token.slice(1, -1)}</code>;
    }
    if (token.startsWith('**') && token.endsWith('**')) {
      return <strong key={idx} className="inline-strong">{token.slice(2, -2)}</strong>;
    }
    return token;
  });
}
