import { Component, computed, input } from '@angular/core';

@Component({
  selector: 'app-result-table',
  template: `
    <div class="table">
      <div class="table__bar">
        <span class="label">Result</span>
        <span class="muted">{{ rowCount() }} {{ rowCount() === 1 ? 'row' : 'rows' }}</span>
      </div>
      @if (rowCount() === 0) {
        <p class="empty muted">The query returned no rows.</p>
      } @else {
        <div class="table__scroll">
          <table>
            <thead>
              <tr>
                @for (column of columns(); track $index) {
                  <th [class.num]="numericColumns()[$index]">{{ column }}</th>
                }
              </tr>
            </thead>
            <tbody>
              @for (row of rows(); track $index) {
                <tr>
                  @for (cell of row; track $index) {
                    <td [class.num]="isNumber(cell)" [class.null]="cell === null">
                      {{ format(cell) }}
                    </td>
                  }
                </tr>
              }
            </tbody>
          </table>
        </div>
      }
    </div>
  `,
  styles: `
    .table {
      border: 1px solid var(--line);
      border-radius: var(--radius);
      overflow: hidden;
    }
    .table__bar {
      display: flex;
      justify-content: space-between;
      padding: 0.5rem 0.75rem;
      border-bottom: 1px solid var(--line);
    }
    .table__scroll {
      max-height: 26rem;
      overflow: auto;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 0.875rem;
    }
    th {
      position: sticky;
      top: 0;
      background: var(--surface-2);
      text-align: left;
      font-weight: 600;
      color: var(--text-muted);
      font-family: var(--mono);
      font-size: 0.8rem;
    }
    th,
    td {
      padding: 0.5rem 0.75rem;
      border-bottom: 1px solid var(--line);
      white-space: nowrap;
    }
    tbody tr:hover {
      background: var(--surface-2);
    }
    th.num,
    td.num {
      text-align: right;
      font-variant-numeric: tabular-nums;
    }
    td.null {
      color: var(--text-muted);
      font-style: italic;
    }
    .empty {
      padding: 1rem 0.75rem;
      margin: 0;
    }
  `,
})
export class ResultTable {
  readonly columns = input.required<string[]>();
  readonly rows = input.required<unknown[][]>();
  readonly rowCount = input.required<number>();

  /** A column is numeric when every non-null value in it is a number. */
  protected readonly numericColumns = computed(() =>
    this.columns().map((_, i) => {
      const values = this.rows()
        .map((row) => row[i])
        .filter((v) => v !== null);
      return values.length > 0 && values.every((v) => typeof v === 'number');
    }),
  );

  isNumber(value: unknown): boolean {
    return typeof value === 'number';
  }

  format(value: unknown): string {
    if (value === null || value === undefined) return 'null';
    if (typeof value === 'number') {
      const decimals = Number.isInteger(value) ? 0 : 2;
      return value.toLocaleString('en-US', {
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals,
      });
    }
    if (Array.isArray(value)) return value.join(', ');
    return String(value);
  }
}
