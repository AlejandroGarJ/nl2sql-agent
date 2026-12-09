import { InlineMarkdownPipe } from './inline-markdown.pipe';

describe('InlineMarkdownPipe', () => {
  const pipe = new InlineMarkdownPipe();

  it('renders bold, italic and code', () => {
    expect(pipe.transform('The **Sports** category, *about* `$5,314`')).toBe(
      'The <strong>Sports</strong> category, <em>about</em> <code>$5,314</code>',
    );
  });

  it('escapes HTML so it is safe for innerHTML', () => {
    expect(pipe.transform('<img src=x onerror=alert(1)> **a**')).toBe(
      '&lt;img src=x onerror=alert(1)&gt; <strong>a</strong>',
    );
  });

  it('returns an empty string for empty input', () => {
    expect(pipe.transform(null)).toBe('');
  });
});
