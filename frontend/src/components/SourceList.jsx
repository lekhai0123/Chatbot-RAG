function SourceList({ sources }) {
  if (!sources || sources.length === 0) return null;

  return (
    <div className="sources">
      <div className="sources-label">Nguồn tham khảo</div>

      {sources.map((source, index) => {
        const scoreLabel = source.rerank_score !== undefined
          ? `↑ ${source.rerank_score.toFixed(3)}`
          : Number(source.score).toFixed(3);

        return (
          <details
            className="source-item"
            key={`${source.doc_id}-${source.chunk_id}-${index}`}
          >
            <summary>
              <span className="source-chevron">›</span>
              <span className="source-name">
                {source.file_name} · chunk {source.chunk_id}
              </span>
              <span className="source-score">{scoreLabel}</span>
            </summary>
            <p className="source-text">{source.text}</p>
          </details>
        );
      })}
    </div>
  );
}

export default SourceList;
