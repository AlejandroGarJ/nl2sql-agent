import { SqlHighlightPipe, formatSql } from './sql-highlight.pipe';

describe('SqlHighlightPipe', () => {
  const pipe = new SqlHighlightPipe();

  it('escapes HTML so it is safe for innerHTML', () => {
    expect(pipe.transform("SELECT '<img onerror=x>'")).not.toContain('<img');
  });

  it('highlights keywords but not text inside strings', () => {
    const html = pipe.transform("select title from film where title = 'select'");
    expect(html).toContain('<span class="tok-kw">SELECT</span>');
    expect(html).toContain(`<span class="tok-str">'select'</span>`);
  });

  it('puts clauses on new lines', () => {
    expect(formatSql('SELECT a FROM t WHERE x = 1 ORDER BY a LIMIT 5')).toBe(
      'SELECT a\nFROM t\nWHERE x = 1\nORDER BY a\nLIMIT 5',
    );
  });
});
