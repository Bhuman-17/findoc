export function sourceLocation(source = {}) {
  if (source.source_kind === 'image') return 'Image';
  if (source.sheet_name) return `Sheet ${source.sheet_name}${source.row_start != null ? ` · rows ${source.row_start}–${source.row_end ?? source.row_start}` : ''}`;
  return `${source.page_number != null ? `Page ${source.page_number}` : source.source_type || 'Document'}${source.table_id ? ` · table ${source.table_id}` : ''}`;
}
