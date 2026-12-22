import React, { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

const MODE_BADGES = {
  llm: { label: "AI Answer (Evidence-Grounded)", bg: "#dcfce7", color: "#166534" },
  grounded_summary: { label: "Document-Grounded Summary", bg: "#dbeafe", color: "#1d4ed8" },
  insufficient_evidence: { label: "Insufficient Evidence", bg: "#fef3c7", color: "#92400e" },
  unavailable: { label: "Service Unavailable", bg: "#fee2e2", color: "#b91c1c" },
};

/**
 * Clean, presentation-ready RAG answer view.
 * - Renders formatted Markdown (headings, tables, lists, bold, callouts).
 * - Places citations inside a collapsed, expandable "View Sources" panel.
 * - Never displays raw retrieval metadata, chunk scores, filenames, or debug flags.
 */
export function KnowledgeAnswerCard({ result, question }) {
  const [sourcesOpen, setSourcesOpen] = useState(false);

  if (!result) return null;

  const badge = MODE_BADGES[result.answer_mode] || MODE_BADGES.grounded_summary;
  const sources = Array.isArray(result.sources) ? result.sources : [];
  const notices = Array.isArray(result.notices) ? result.notices : [];

  return (
    <article className="vp-rag-card" aria-label="Knowledge Assistant Answer">
      <header className="vp-rag-card-header">
        <div>
          <div className="vp-rag-label">Knowledge Guidance Answer</div>
          {question && <div className="vp-rag-question">{question}</div>}
        </div>
        <span
          className="vp-rag-mode-pill"
          style={{ backgroundColor: badge.bg, color: badge.color }}
        >
          {badge.label}
        </span>
      </header>

      {notices.length > 0 && (
        <div className="vp-rag-notices" role="note">
          {notices.map((notice, i) => (
            <div key={i} className="vp-rag-notice-item">
              <span aria-hidden="true">ℹ</span>
              <span>{notice}</span>
            </div>
          ))}
        </div>
      )}

      <div className="vp-rag-markdown">
        <ReactMarkdown remarkPlugins={[remarkGfm]}>
          {result.answer_markdown || "No answer could be generated."}
        </ReactMarkdown>
      </div>

      {sources.length > 0 && (
        <div className="vp-rag-sources-wrap">
          <button
            type="button"
            className="vp-rag-sources-toggle"
            aria-expanded={sourcesOpen}
            onClick={() => setSourcesOpen((prev) => !prev)}
          >
            <span>{sourcesOpen ? "▾" : "▸"} View Sources ({sources.length})</span>
            <span className="vp-rag-sources-hint">
              {sourcesOpen ? "Hide references" : "Expand document references"}
            </span>
          </button>

          {sourcesOpen && (
            <ol className="vp-rag-sources-list">
              {sources.map((src) => (
                <li key={`${src.ref}-${src.title}-${src.page}`} className="vp-rag-source-item">
                  <div className="vp-rag-source-top">
                    <strong className="vp-rag-source-title">
                      [{src.ref}] {src.title}
                    </strong>
                    <span className="vp-rag-source-loc">
                      {src.page ? `Page ${src.page}` : "Document"}
                      {src.section ? ` · ${src.section}` : ""}
                    </span>
                  </div>
                  <div className="vp-rag-source-badges">
                    {src.category_label && (
                      <span className="vp-src-chip">{src.category_label}</span>
                    )}
                    {src.status_label && (
                      <span className="vp-src-chip muted">{src.status_label}</span>
                    )}
                    {src.rule_badge && (
                      <span className="vp-src-chip outline">{src.rule_badge}</span>
                    )}
                  </div>
                  {src.excerpt && <p className="vp-rag-source-excerpt">{src.excerpt}</p>}
                </li>
              ))}
            </ol>
          )}
        </div>
      )}
    </article>
  );
}
