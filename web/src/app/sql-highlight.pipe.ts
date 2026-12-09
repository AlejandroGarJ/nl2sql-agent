import { Pipe, PipeTransform } from '@angular/core';

const KEYWORDS = [
  'SELECT',
  'FROM',
  'WHERE',
  'JOIN',
  'LEFT',
  'RIGHT',
  'INNER',
  'OUTER',
  'FULL',
  'CROSS',
  'ON',
  'USING',
  'GROUP',
  'BY',
  'ORDER',
  'HAVING',
  'LIMIT',
  'OFFSET',
  'AS',
  'AND',
  'OR',
  'NOT',
  'IN',
  'IS',
  'NULL',
  'LIKE',
  'ILIKE',
  'BETWEEN',
  'CASE',
  'WHEN',
  'THEN',
  'ELSE',
  'END',
  'DISTINCT',
  'UNION',
  'ALL',
  'EXCEPT',
  'INTERSECT',
  'WITH',
  'OVER',
  'PARTITION',
  'DESC',
  'ASC',
  'EXISTS',
  'FILTER',
  'INTERVAL',
  'DELETE',
  'UPDATE',
  'INSERT',
  'INTO',
  'DROP',
  'TRUNCATE',
  'CREATE',
  'ALTER',
  'SET',
  'VALUES',
  'RETURNING',
];
const KEYWORD_RE = new RegExp(`\\b(${KEYWORDS.join('|')})\\b`, 'gi');
const STRING_RE = /('(?:[^']|'')*')/g;
const NUMBER_RE = /\b(\d+(?:\.\d+)?)\b/g;

const CLAUSE_RE =
  /\s+\b(FROM|WHERE|(?:LEFT |RIGHT |INNER |FULL |CROSS )?JOIN|GROUP BY|ORDER BY|HAVING|LIMIT|UNION(?: ALL)?|EXCEPT|INTERSECT)\b/gi;

/** Puts each main clause on its own line (outside string literals). */
export function formatSql(sql: string): string {
  return sql
    .split(STRING_RE)
    .map((part, i) =>
      i % 2 === 1 ? part : part.replace(CLAUSE_RE, (_m, clause: string) => `\n${clause}`),
    )
    .join('')
    .trim();
}

function escapeHtml(text: string): string {
  return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

/**
 * Minimal SQL syntax highlighting. The input is HTML-escaped first and only
 * <span> tags with fixed classes are added, so it is safe for [innerHTML].
 */
@Pipe({ name: 'sqlHighlight' })
export class SqlHighlightPipe implements PipeTransform {
  transform(sql: string | null | undefined): string {
    if (!sql) return '';
    // Split on string literals so keywords inside quotes are left alone.
    return escapeHtml(formatSql(sql))
      .split(STRING_RE)
      .map((part, i) =>
        i % 2 === 1
          ? `<span class="tok-str">${part}</span>`
          : part
              .replace(KEYWORD_RE, (k) => `<span class="tok-kw">${k.toUpperCase()}</span>`)
              .replace(NUMBER_RE, '<span class="tok-num">$1</span>'),
      )
      .join('');
  }
}
