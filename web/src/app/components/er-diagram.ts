import { Component, computed, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { catchError, of } from 'rxjs';

import { ApiService } from '../api.service';
import { SchemaColumn, SchemaTable } from '../models';

/** Columns present in most tables that only add noise to the diagram. */
const HIDDEN_COLUMNS = new Set(['last_update', 'fulltext']);

/**
 * Hand-picked layout: one array per column of the diagram, top to bottom.
 * Related tables sit next to each other so most relationship lines are short.
 * Tables not listed here go to an extra column at the end.
 */
const LAYOUT: string[][] = [
  ['actor', 'film_actor', 'language'],
  ['film', 'film_category', 'category'],
  ['inventory', 'rental', 'payment'],
  ['store', 'staff', 'customer'],
  ['address', 'city', 'country'],
];

const BOX_WIDTH = 186;
const COLUMN_GAP = 58;
const HEADER_HEIGHT = 26;
const ROW_HEIGHT = 17;
const BOX_GAP = 22;
const PADDING = 24;

interface Box {
  table: SchemaTable;
  columns: SchemaColumn[];
  col: number;
  x: number;
  y: number;
  height: number;
}

interface Edge {
  id: string;
  path: string;
  label: string;
}

/** An info icon that shows the entity-relationship diagram of the database on hover. */
@Component({
  selector: 'app-er-diagram',
  template: `
    <span
      class="er"
      [class.er--open]="pinned()"
      (mouseleave)="pinned.set(false)"
      (keydown.escape)="pinned.set(false)"
    >
      <button
        type="button"
        class="er__icon"
        aria-label="Show the database diagram"
        aria-describedby="er-popover"
        (click)="pinned.set(!pinned())"
      >
        i
      </button>
      <span class="er__popover" id="er-popover" role="tooltip">
        <span class="er__card">
          <span class="er__head">
            <strong>Pagila database</strong>
            <span class="muted">{{ boxes().length }} tables · a DVD rental store</span>
            <span class="legend">
              <span class="badge">PK</span> primary key <span class="fk-dot"></span> foreign key
            </span>
          </span>
          @if (failed()) {
            <span class="muted">The schema could not be loaded. Is the API running?</span>
          } @else if (boxes().length) {
            <svg
              [attr.viewBox]="'0 0 ' + size().width + ' ' + size().height"
              role="img"
              aria-label="Entity-relationship diagram of the Pagila database"
            >
              <defs>
                <marker
                  id="er-arrow"
                  viewBox="0 0 10 10"
                  refX="9"
                  refY="5"
                  markerWidth="7"
                  markerHeight="7"
                  orient="auto-start-reverse"
                >
                  <path d="M0,0 L10,5 L0,10 z" class="arrow" />
                </marker>
              </defs>

              @for (edge of edges(); track edge.id) {
                <path class="edge" [attr.d]="edge.path" marker-end="url(#er-arrow)">
                  <title>{{ edge.label }}</title>
                </path>
              }

              @for (box of boxes(); track box.table.name) {
                <g [attr.transform]="'translate(' + box.x + ',' + box.y + ')'">
                  <title>{{ box.table.description }}</title>
                  <rect class="box" [attr.width]="boxWidth" [attr.height]="box.height" rx="6" />
                  <path class="box__head" [attr.d]="headPath" />
                  <text class="box__title" x="10" y="17">{{ box.table.name }}</text>
                  @for (column of box.columns; track column.name; let i = $index) {
                    <text
                      class="col"
                      [class.col--pk]="column.primary_key"
                      [class.col--fk]="column.references"
                      x="10"
                      [attr.y]="headerHeight + i * rowHeight + 13"
                    >
                      {{ column.name }}
                    </text>
                    @if (column.name.length < 18) {
                      <text
                        class="col__type"
                        [attr.x]="boxWidth - 10"
                        [attr.y]="headerHeight + i * rowHeight + 13"
                      >
                        {{ column.primary_key ? 'PK' : shortType(column.type) }}
                      </text>
                    }
                  }
                </g>
              }
            </svg>
          } @else {
            <span class="muted">Loading…</span>
          }
        </span>
      </span>
    </span>
  `,
  styles: `
    .er {
      position: static;
      display: inline-block;
      vertical-align: middle;
      margin-left: 0.35rem;
    }
    .er__icon {
      width: 1.15rem;
      height: 1.15rem;
      border-radius: 50%;
      border: 1.5px solid var(--brand);
      background: none;
      color: var(--brand);
      font:
        italic 700 0.75rem/1 Georgia,
        serif;
      padding: 0;
      display: inline-grid;
      place-items: center;
    }
    .er__icon:hover,
    .er__icon:focus-visible {
      background: var(--brand);
      color: #000;
    }

    /* Hidden until the icon (or the popover itself) is hovered or focused. */
    .er__popover {
      position: absolute;
      z-index: 20;
      left: 0;
      right: 0;
      top: calc(100% - 2.5rem);
      padding-top: 2.5rem; /* invisible bridge so the cursor can move onto the diagram */
      visibility: hidden;
      opacity: 0;
      transform: translateY(-4px);
      transition:
        opacity 0.15s ease,
        transform 0.15s ease,
        visibility 0.15s;
    }
    .er:hover .er__popover,
    .er:focus-within .er__popover,
    .er--open .er__popover {
      visibility: visible;
      opacity: 1;
      transform: none;
    }
    .er__card {
      display: grid;
      gap: 0.75rem;
      background: var(--surface);
      border: 1px solid var(--brand);
      border-radius: var(--radius);
      padding: 1rem 1.25rem;
      box-shadow: 0 20px 60px rgb(0 0 0 / 0.6);
      font-size: 0.85rem;
      color: var(--text);
    }
    .er__head {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.75rem;
    }
    .legend {
      margin-left: auto;
      display: inline-flex;
      align-items: center;
      gap: 0.4rem;
      color: var(--text-muted);
      font-size: 0.8rem;
    }
    .badge {
      padding: 0 0.35rem;
      border-radius: 4px;
      font-size: 0.65rem;
      font-weight: 700;
      color: #000;
      background: var(--brand);
    }
    .fk-dot {
      width: 1.4rem;
      height: 2px;
      margin-left: 0.6rem;
      background: var(--brand);
    }
    svg {
      width: 100%;
      height: auto;
      max-height: 75vh;
      font-family: var(--mono);
    }
    .box {
      fill: var(--bg);
      stroke: var(--line);
    }
    .box__head {
      fill: var(--surface-2);
    }
    .box__title {
      fill: var(--brand);
      font-size: 12px;
      font-weight: 700;
    }
    .col {
      fill: var(--text-muted);
      font-size: 11px;
    }
    .col--pk {
      fill: var(--text);
      font-weight: 700;
    }
    .col--fk {
      fill: var(--brand);
    }
    .col__type {
      fill: #5c5c5c;
      font-size: 10px;
      text-anchor: end;
    }
    .edge {
      fill: none;
      stroke: var(--brand);
      stroke-width: 1.2;
      opacity: 0.55;
    }
    .edge:hover {
      opacity: 1;
      stroke-width: 2;
    }
    .arrow {
      fill: var(--brand);
    }
  `,
})
export class ErDiagram {
  private readonly api = inject(ApiService);

  protected readonly boxWidth = BOX_WIDTH;
  protected readonly headerHeight = HEADER_HEIGHT;
  protected readonly rowHeight = ROW_HEIGHT;
  /** Header background with rounded top corners only. */
  protected readonly headPath = `M0,6 a6,6 0 0 1 6,-6 h${BOX_WIDTH - 12} a6,6 0 0 1 6,6 v${HEADER_HEIGHT - 6} h-${BOX_WIDTH} z`;

  /** Clicking the icon pins the diagram open (useful on touch screens). */
  protected readonly pinned = signal(false);
  protected readonly failed = signal(false);

  private readonly tables = toSignal(
    this.api.schema().pipe(
      catchError(() => {
        this.failed.set(true);
        return of([] as SchemaTable[]);
      }),
    ),
    { initialValue: [] as SchemaTable[] },
  );

  protected readonly boxes = computed<Box[]>(() => {
    const byName = new Map(this.tables().map((t) => [t.name, t]));
    const placed = new Set(LAYOUT.flat());
    const extra = this.tables()
      .map((t) => t.name)
      .filter((name) => !placed.has(name));
    const layout = extra.length ? [...LAYOUT, extra] : LAYOUT;

    const boxes: Box[] = [];
    layout.forEach((names, col) => {
      let y = PADDING;
      for (const name of names) {
        const table = byName.get(name);
        if (!table) continue;
        const columns = table.columns.filter((c) => !HIDDEN_COLUMNS.has(c.name));
        const height = HEADER_HEIGHT + columns.length * ROW_HEIGHT + 6;
        boxes.push({ table, columns, col, x: PADDING + col * (BOX_WIDTH + COLUMN_GAP), y, height });
        y += height + BOX_GAP;
      }
    });
    return boxes;
  });

  protected readonly size = computed(() => {
    const boxes = this.boxes();
    const width = Math.max(...boxes.map((b) => b.x + BOX_WIDTH), 0) + PADDING;
    const height = Math.max(...boxes.map((b) => b.y + b.height), 0) + PADDING;
    return { width, height };
  });

  /** One line per foreign key, from the referencing column to the referenced column. */
  protected readonly edges = computed<Edge[]>(() => {
    const boxes = new Map(this.boxes().map((b) => [b.table.name, b]));
    const rowY = (box: Box, column: string) => {
      const i = box.columns.findIndex((c) => c.name === column);
      return box.y + HEADER_HEIGHT + Math.max(i, 0) * ROW_HEIGHT + ROW_HEIGHT / 2 + 1;
    };

    const edges: Edge[] = [];
    for (const src of boxes.values()) {
      for (const column of src.columns) {
        if (!column.references) continue;
        const [dstName, dstColumn] = column.references.split('.');
        const dst = boxes.get(dstName);
        if (!dst) continue;

        const y1 = rowY(src, column.name);
        const y2 = rowY(dst, dstColumn);
        let path: string;
        if (src.col === dst.col) {
          // Same column: loop out on the left side.
          const x = src.x;
          const bend = 22 + Math.abs(y2 - y1) * 0.08;
          path = `M${x},${y1} C${x - bend},${y1} ${x - bend},${y2} ${x},${y2}`;
        } else {
          const leftToRight = src.col < dst.col;
          const x1 = leftToRight ? src.x + BOX_WIDTH : src.x;
          const x2 = leftToRight ? dst.x : dst.x + BOX_WIDTH;
          const mid = (x1 + x2) / 2;
          path = `M${x1},${y1} C${mid},${y1} ${mid},${y2} ${x2},${y2}`;
        }
        edges.push({
          id: `${src.table.name}.${column.name}`,
          path,
          label: `${src.table.name}.${column.name} → ${column.references}`,
        });
      }
    }
    return edges;
  });

  protected shortType(type: string): string {
    return type
      .replace('timestamp with time zone', 'timestamptz')
      .replace('character varying', 'varchar')
      .replace('mpaa_rating', 'rating');
  }
}
