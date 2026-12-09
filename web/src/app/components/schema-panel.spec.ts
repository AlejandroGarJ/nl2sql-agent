import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { SchemaTable } from '../models';
import { SchemaPanel } from './schema-panel';

const SCHEMA: SchemaTable[] = [
  {
    name: 'film',
    group: 'Films',
    description: 'Movies in the catalogue.',
    columns: [
      { name: 'film_id', type: 'integer', primary_key: true, references: null, values: null },
      {
        name: 'rating',
        type: 'mpaa_rating',
        primary_key: false,
        references: null,
        values: ['G', 'PG'],
      },
      {
        name: 'last_update',
        type: 'timestamp',
        primary_key: false,
        references: null,
        values: null,
      },
    ],
  },
  {
    name: 'payment',
    group: 'Rentals & payments',
    description: 'Money paid by customers.',
    columns: [
      {
        name: 'customer_id',
        type: 'integer',
        primary_key: false,
        references: 'customer.customer_id',
        values: null,
      },
    ],
  },
];

describe('SchemaPanel', () => {
  it('groups tables and expands columns on click', async () => {
    TestBed.configureTestingModule({
      imports: [SchemaPanel],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    const fixture = TestBed.createComponent(SchemaPanel);
    fixture.componentRef.setInput('open', true);
    fixture.detectChanges();
    TestBed.inject(HttpTestingController).expectOne('/api/schema').flush(SCHEMA);
    await fixture.whenStable();

    const el: HTMLElement = fixture.nativeElement;
    expect([...el.querySelectorAll('h3')].map((h) => h.textContent)).toEqual([
      'Films',
      'Rentals & payments',
    ]);

    (el.querySelector('.table-btn') as HTMLButtonElement).click();
    await fixture.whenStable();
    const columns = el.querySelector('.columns')!.textContent!;
    expect(columns).toContain('PK');
    expect(columns).toContain('G · PG');
    expect(columns).not.toContain('last_update');
  });
});
