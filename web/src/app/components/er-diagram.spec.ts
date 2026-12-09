import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { SchemaTable } from '../models';
import { ErDiagram } from './er-diagram';

const col = (name: string, extra: Partial<SchemaTable['columns'][0]> = {}) => ({
  name,
  type: 'integer',
  primary_key: false,
  references: null,
  values: null,
  ...extra,
});

const SCHEMA: SchemaTable[] = [
  {
    name: 'film',
    group: 'Films',
    description: 'Movies',
    columns: [col('film_id', { primary_key: true }), col('last_update')],
  },
  {
    name: 'inventory',
    group: 'Stores',
    description: 'Copies',
    columns: [
      col('inventory_id', { primary_key: true }),
      col('film_id', { references: 'film.film_id' }),
    ],
  },
];

describe('ErDiagram', () => {
  it('draws one box per table and one line per foreign key', async () => {
    TestBed.configureTestingModule({
      imports: [ErDiagram],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    const fixture = TestBed.createComponent(ErDiagram);
    fixture.detectChanges();
    TestBed.inject(HttpTestingController).expectOne('/api/schema').flush(SCHEMA);
    await fixture.whenStable();

    const el: HTMLElement = fixture.nativeElement;
    const titles = [...el.querySelectorAll('.box__title')].map((t) => t.textContent?.trim());
    expect(titles).toEqual(['film', 'inventory']);
    expect(el.querySelectorAll('.edge').length).toBe(1);
    expect(el.querySelector('.edge title')?.textContent).toBe('inventory.film_id → film.film_id');
    expect(el.textContent).not.toContain('last_update');
  });

  it('pins the diagram open on click', async () => {
    TestBed.configureTestingModule({
      imports: [ErDiagram],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    const fixture = TestBed.createComponent(ErDiagram);
    fixture.detectChanges();
    (fixture.nativeElement.querySelector('.er__icon') as HTMLButtonElement).click();
    await fixture.whenStable();
    expect(fixture.nativeElement.querySelector('.er--open')).toBeTruthy();
  });
});
