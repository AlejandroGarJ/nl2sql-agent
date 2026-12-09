import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

import { AskResponse, Health, SchemaTable } from './models';

@Injectable({ providedIn: 'root' })
export class ApiService {
  private readonly http = inject(HttpClient);

  ask(question: string): Observable<AskResponse> {
    return this.http.post<AskResponse>('/api/ask', { question });
  }

  schema(): Observable<SchemaTable[]> {
    return this.http.get<SchemaTable[]>('/api/schema');
  }

  health(): Observable<Health> {
    return this.http.get<Health>('/api/health');
  }
}
