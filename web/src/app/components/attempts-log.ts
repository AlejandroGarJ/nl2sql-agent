import { Component, computed, input } from '@angular/core';

import { Attempt } from '../models';

const LABELS: Record<Attempt['status'], string> = {
  ok: 'Executed',
  blocked: 'Blocked by the SQL guard',
  db_error: 'Rejected by PostgreSQL',
};

/** Shows every query the agent tried, including the ones the guardrails stopped. */
@Component({
  selector: 'app-attempts-log',
  template: `
    <details class="log" [open]="hasRejections()">
      <summary>
        <span class="label">Agent steps</span>
        <span class="muted">
          {{ attempts().length }} {{ attempts().length === 1 ? 'query' : 'queries' }}
          @if (hasRejections()) {
            · <span class="warn">{{ rejected() }} stopped</span>
          }
        </span>
      </summary>
      <ol>
        @for (attempt of attempts(); track $index) {
          <li [class]="attempt.status">
            <span class="dot" aria-hidden="true"></span>
            <div>
              <strong>{{ labels[attempt.status] }}</strong>
              <code>{{ attempt.sql }}</code>
              @if (attempt.error) {
                <p class="reason">{{ attempt.error }}</p>
              }
            </div>
          </li>
        }
      </ol>
    </details>
  `,
  styles: `
    .log {
      border: 1px solid var(--line);
      border-radius: var(--radius);
      padding: 0.5rem 0.75rem;
    }
    summary {
      font-size: 0.85rem;
      display: flex;
      justify-content: space-between;
      cursor: pointer;
      list-style: none;
    }
    summary::-webkit-details-marker {
      display: none;
    }
    .warn {
      color: var(--warn);
    }
    ol {
      list-style: none;
      margin: 0.75rem 0 0.25rem;
      padding: 0;
      display: grid;
      gap: 0.75rem;
    }
    li {
      display: grid;
      grid-template-columns: 0.75rem 1fr;
      gap: 0.75rem;
      font-size: 0.875rem;
    }
    .dot {
      width: 0.625rem;
      height: 0.625rem;
      border-radius: 50%;
      margin-top: 0.3rem;
      background: var(--brand);
    }
    li.blocked .dot,
    li.db_error .dot {
      background: var(--warn);
    }
    li.blocked strong,
    li.db_error strong {
      color: var(--warn);
    }
    code {
      display: block;
      margin-top: 0.25rem;
      font: 0.8rem/1.5 var(--mono);
      color: var(--text-muted);
      word-break: break-word;
    }
    .reason {
      margin: 0.25rem 0 0;
      color: var(--text);
    }
  `,
})
export class AttemptsLog {
  readonly attempts = input.required<Attempt[]>();
  protected readonly labels = LABELS;
  protected readonly rejected = computed(
    () => this.attempts().filter((a) => a.status !== 'ok').length,
  );
  protected readonly hasRejections = computed(() => this.rejected() > 0);
}
