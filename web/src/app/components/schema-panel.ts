import { Component, computed, inject, input, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { catchError, of } from 'rxjs';

import { ApiService } from '../api.service';
import { SchemaTable } from '../models';

/** Columns present in every table that only add noise to the overview. */
const HIDDEN_COLUMNS = new Set(['last_update', 'fulltext']);

/** Explains what is in the database: tables by topic, columns and relationships. */
@Component({
  selector: 'app-schema-panel',
  template: `
    <details class="schema" [open]="open()">
      <summary>
        <span class="label">What's in the database</span>
        <span class="muted">{{ tables().length }} tables · Pagila, a DVD rental store</span>
      </summary>

      @if (failed()) {
        <p class="muted">The schema could not be loaded. Is the API running?</p>
      } @else {
        <p class="flow">
          <span class="muted">How it connects:</span>&nbsp; <code>customer</code> →
          <code>rental</code> → <code>inventory</code> → <code>film</code> →
          <code>film_category</code> / <code>film_actor</code> · <code>payment</code> belongs to a
          <code>rental</code> · every <code>inventory</code> copy is in a <code>store</code>
        </p>

        <div class="groups">
          @for (group of groups(); track group.name) {
            <section class="group">
              <h3>{{ group.name }}</h3>
              <ul>
                @for (table of group.tables; track table.name) {
                  <li>
                    <button
                      type="button"
                      class="table-btn"
                      [class.active]="selected() === table.name"
                      [attr.aria-expanded]="selected() === table.name"
                      (click)="toggle(table.name)"
                    >
                      <code>{{ table.name }}</code>
                      <span class="muted">{{ table.description }}</span>
                    </button>
                    @if (selected() === table.name) {
                      <table class="columns">
                        <tbody>
                          @for (column of visible(table); track column.name) {
                            <tr>
                              <td>
                                <code>{{ column.name }}</code>
                                @if (column.primary_key) {
                                  <span class="badge">PK</span>
                                }
                                @if (column.references) {
                                  <span class="ref">→ {{ column.references }}</span>
                                }
                              </td>
                              <td class="muted">
                                {{ column.values ? column.values.join(' · ') : column.type }}
                              </td>
                            </tr>
                          }
                        </tbody>
                      </table>
                    }
                  </li>
                }
              </ul>
            </section>
          }
        </div>
      }
    </details>
  `,
  styles: `
    .schema {
      border: 1px solid var(--line);
      border-radius: var(--radius);
      padding: 0.75rem 1rem;
      background: var(--surface);
    }
    summary {
      display: flex;
      justify-content: space-between;
      gap: 1rem;
      cursor: pointer;
      list-style: none;
      font-size: 0.85rem;
    }
    summary::-webkit-details-marker {
      display: none;
    }
    summary::after {
      content: '+';
      color: var(--brand);
      font-weight: 700;
    }
    details[open] summary::after {
      content: '−';
    }
    summary .muted {
      margin-left: auto;
    }
    .flow {
      margin: 1rem 0;
      font-size: 0.85rem;
      line-height: 1.9;
    }
    code {
      font-family: var(--mono);
      font-size: 0.8rem;
      color: var(--brand);
    }
    .groups {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
      gap: 1rem;
    }
    .group h3 {
      margin: 0 0 0.5rem;
      font-size: 0.9rem;
    }
    ul {
      list-style: none;
      margin: 0;
      padding: 0;
      display: grid;
      gap: 0.25rem;
    }
    .table-btn {
      width: 100%;
      display: grid;
      gap: 0.1rem;
      text-align: left;
      background: none;
      border: 1px solid transparent;
      border-radius: 6px;
      padding: 0.4rem 0.5rem;
      color: var(--text);
      font-size: 0.8rem;
    }
    .table-btn:hover,
    .table-btn.active {
      background: var(--surface-2);
      border-color: var(--line);
    }
    .columns {
      width: 100%;
      border-collapse: collapse;
      margin: 0.25rem 0 0.5rem;
      font-size: 0.75rem;
    }
    .columns td {
      padding: 0.25rem 0.5rem;
      border-bottom: 1px solid var(--line);
      vertical-align: top;
    }
    .columns code {
      color: var(--text);
    }
    .badge {
      margin-left: 0.35rem;
      padding: 0 0.35rem;
      border-radius: 4px;
      font-size: 0.65rem;
      font-weight: 700;
      color: #000;
      background: var(--brand);
    }
    .ref {
      display: block;
      color: var(--brand);
      font: 0.7rem var(--mono);
      white-space: nowrap;
    }
  `,
})
export class SchemaPanel {
  readonly open = input(false);

  private readonly api = inject(ApiService);
  protected readonly failed = signal(false);
  protected readonly selected = signal<string | null>(null);
  protected readonly tables = toSignal(
    this.api.schema().pipe(
      catchError(() => {
        this.failed.set(true);
        return of([] as SchemaTable[]);
      }),
    ),
    { initialValue: [] as SchemaTable[] },
  );

  protected readonly groups = computed(() => {
    const groups: { name: string; tables: SchemaTable[] }[] = [];
    for (const table of this.tables()) {
      let group = groups.find((g) => g.name === table.group);
      if (!group) {
        group = { name: table.group, tables: [] };
        groups.push(group);
      }
      group.tables.push(table);
    }
    return groups;
  });

  toggle(name: string): void {
    this.selected.update((current) => (current === name ? null : name));
  }

  visible(table: SchemaTable) {
    return table.columns.filter((c) => !HIDDEN_COLUMNS.has(c.name));
  }
}
