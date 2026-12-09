import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { App } from './app';
import { AskResponse } from './models';

const RESPONSE: AskResponse = {
  question: 'How many films?',
  status: 'answered',
  answer: 'There are 1000 films.',
  sql: 'SELECT COUNT(*) FROM film LIMIT 200',
  columns: ['count'],
  rows: [[1000]],
  row_count: 1,
  attempts: [
    {
      sql: 'DELETE FROM film',
      status: 'blocked',
      error: 'Only read queries (SELECT) are allowed.',
    },
    { sql: 'SELECT COUNT(*) FROM film', status: 'ok', error: null },
  ],
  model: 'qwen3:8b',
  latency_s: 3.2,
};

describe('App', () => {
  let http: HttpTestingController;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [App],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
  });

  it('shows the model from the health check', async () => {
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    http.expectOne('/api/health').flush({ status: 'ok', model: 'qwen3:8b' });
    await fixture.whenStable();
    expect(fixture.nativeElement.querySelector('.top__meta').textContent).toContain('qwen3:8b');
  });

  it('asks a question and renders answer, SQL, blocked attempt and rows', async () => {
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    http.expectOne('/api/health').flush({ status: 'ok', model: 'qwen3:8b' });

    fixture.componentInstance['ask']('How many films?');
    const req = http.expectOne('/api/ask');
    expect(req.request.body).toEqual({ question: 'How many films?' });
    req.flush(RESPONSE);
    await fixture.whenStable();

    const el: HTMLElement = fixture.nativeElement;
    expect(el.querySelector('.answer__text')?.textContent).toContain('There are 1000 films.');
    expect(el.querySelector('app-sql-block')?.textContent).toContain('SELECT');
    expect(el.querySelector('app-attempts-log')?.textContent).toContain('Blocked by the SQL guard');
    expect(el.querySelector('td')?.textContent).toContain('1,000');
  });

  it('shows a helpful message when the API is down', async () => {
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    http.expectOne('/api/health').error(new ProgressEvent('error'));
    fixture.componentInstance['ask']('How many films?');
    http.expectOne('/api/ask').error(new ProgressEvent('error'));
    await fixture.whenStable();
    expect(fixture.nativeElement.querySelector('.card--error').textContent).toContain('uvicorn');
  });
});
