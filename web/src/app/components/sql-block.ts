import { Component, computed, input, signal } from '@angular/core';

import { SqlHighlightPipe, formatSql } from '../sql-highlight.pipe';

@Component({
  selector: 'app-sql-block',
  imports: [SqlHighlightPipe],
  template: `
    <div class="sql">
      <div class="sql__bar">
        <span class="label">SQL</span>
        <button type="button" class="ghost" (click)="copy()">
          {{ copied() ? 'Copied' : 'Copy' }}
        </button>
      </div>
      <pre><code [innerHTML]="sql() | sqlHighlight"></code></pre>
    </div>
  `,
  styles: `
    .sql {
      border: 1px solid var(--line);
      border-radius: var(--radius);
      background: var(--code-bg);
      overflow: hidden;
    }
    .sql__bar {
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding: 0.5rem 0.75rem;
      border-bottom: 1px solid var(--line);
    }
    pre {
      margin: 0;
      padding: 1rem;
      overflow-x: auto;
      font: 0.875rem/1.6 var(--mono);
      white-space: pre-wrap;
    }
  `,
})
export class SqlBlock {
  readonly sql = input.required<string>();
  protected readonly copied = signal(false);
  private readonly formatted = computed(() => formatSql(this.sql()));

  async copy(): Promise<void> {
    await navigator.clipboard.writeText(this.formatted());
    this.copied.set(true);
    setTimeout(() => this.copied.set(false), 1500);
  }
}
