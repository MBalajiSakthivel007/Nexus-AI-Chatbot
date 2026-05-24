import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient, HttpClientModule } from '@angular/common/http';
import { timeout } from 'rxjs';
import { Chat } from './chat/chat';
import { environment } from '../environments/environment';

const API = environment.apiUrl;
const AUTH_TIMEOUT_MS = 10000;

interface AuthResponse {
  authenticated: boolean;
  user: { id: number; username: string } | null;
  error?: string;
}

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [CommonModule, FormsModule, HttpClientModule, Chat],
  template: `
    <div *ngIf="authChecked && !isLoggedIn" class="login-wrapper">
      <div class="login-card">
        <div class="login-header">
          <div class="logo">N</div>
          <h1>NEXUS CONSOLE</h1>
          <p>{{ isSignupMode ? 'CREATE YOUR ACCOUNT' : 'SECURE CHAT ACCESS' }}</p>
        </div>

        <div class="login-form">
          <div class="form-group">
            <label>USERNAME</label>
            <input [(ngModel)]="username" type="text" placeholder="Enter username" autocomplete="username">
          </div>
          <div class="form-group">
            <label>PASSWORD</label>
            <input [(ngModel)]="password" type="password" placeholder="Enter password" autocomplete="current-password">
          </div>

          <button type="button" (click)="submitAuth()" class="btn-login" [disabled]="isAuthBusy || !username.trim() || !password">
            {{ isAuthBusy ? 'PLEASE WAIT...' : (isSignupMode ? 'CREATE ACCOUNT' : 'LOGIN') }}
          </button>

          <button type="button" class="btn-switch" (click)="toggleMode()" [disabled]="isAuthBusy">
            {{ isSignupMode ? 'Already have an account? Login' : 'New user? Create account' }}
          </button>

          <button type="button" class="btn-guest" (click)="continueAsGuest()" [disabled]="isAuthBusy">
            Continue as guest
          </button>
        </div>

        <div *ngIf="authError" class="login-error">{{ authError }}</div>
      </div>
    </div>

    <div *ngIf="!authChecked" class="login-wrapper">
      <div class="login-card compact">Checking session...</div>
    </div>

    <ng-container *ngIf="authChecked && isLoggedIn">
      <app-chat></app-chat>
      <button type="button" class="logout-pill" (click)="logout()" [disabled]="isAuthBusy">
        {{ currentUsername }} / Logout
      </button>
    </ng-container>
  `,
  styles: [`
    .login-wrapper {
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      background: #f8fafc;
      color: #111827;
      font-family: Inter, Arial, sans-serif;
    }
    .login-card {
      width: min(420px, calc(100vw - 32px));
      padding: 42px;
      background: #fff;
      border: 1px solid #e5e7eb;
      border-radius: 12px;
      box-shadow: 0 24px 60px rgba(15, 23, 42, 0.08);
      text-align: center;
    }
    .login-card.compact {
      width: auto;
      padding: 24px 32px;
      font-weight: 700;
      color: #374151;
    }
    .logo {
      width: 48px;
      height: 48px;
      background: #2563eb;
      color: #fff;
      border-radius: 10px;
      display: flex;
      align-items: center;
      justify-content: center;
      font-weight: 900;
      font-size: 24px;
      margin: 0 auto 18px;
    }
    h1 {
      font-size: 22px;
      font-weight: 800;
      margin: 0 0 6px;
    }
    p {
      font-size: 11px;
      font-weight: 800;
      color: #64748b;
      letter-spacing: 1.6px;
      margin: 0;
    }
    .login-form {
      margin-top: 34px;
      text-align: left;
    }
    .form-group {
      margin-bottom: 18px;
    }
    label {
      display: block;
      font-size: 11px;
      font-weight: 800;
      color: #374151;
      margin-bottom: 8px;
      letter-spacing: 0.8px;
    }
    input {
      width: 100%;
      padding: 14px;
      background: #fff;
      border: 2px solid #cbd5e1;
      border-radius: 8px;
      outline: none;
      font-family: inherit;
      color: #0f172a;
      box-sizing: border-box;
    }
    input:focus {
      border-color: #2563eb;
      box-shadow: 0 0 0 4px rgba(37, 99, 235, 0.12);
    }
    .btn-login,
    .btn-switch,
    .btn-guest {
      width: 100%;
      border: none;
      border-radius: 8px;
      font-weight: 800;
      cursor: pointer;
      font-family: inherit;
    }
    .btn-login {
      padding: 14px;
      background: #2563eb;
      color: #fff;
      margin-top: 4px;
    }
    .btn-switch {
      padding: 12px;
      background: transparent;
      color: #2563eb;
      margin-top: 10px;
    }
    .btn-guest {
      padding: 12px;
      background: #f8fafc;
      color: #334155;
      border: 1px solid #cbd5e1;
      margin-top: 8px;
    }
    button:disabled {
      opacity: 0.55;
      cursor: not-allowed;
    }
    .login-error {
      margin-top: 18px;
      padding: 10px;
      border-radius: 8px;
      background: #fef2f2;
      color: #b91c1c;
      font-size: 12px;
      font-weight: 700;
      text-align: center;
    }
    .logout-pill {
      position: fixed;
      top: 18px;
      right: 24px;
      z-index: 100;
      border: 1px solid #cbd5e1;
      background: #fff;
      color: #334155;
      padding: 8px 12px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 800;
      cursor: pointer;
      box-shadow: 0 8px 18px rgba(15, 23, 42, 0.08);
    }
  `]
})
export class App implements OnInit {
  authChecked = false;
  isLoggedIn = false;
  isSignupMode = false;
  isAuthBusy = false;
  isGuestMode = false;
  username = '';
  password = '';
  currentUsername = '';
  authError = '';

  private readonly httpOptions = { withCredentials: true };

  constructor(private http: HttpClient) {}

  ngOnInit() {
    this.checkSession();
  }

  checkSession() {
    this.http.get<AuthResponse>(`${API}/auth/status/`, this.httpOptions).pipe(
      timeout(AUTH_TIMEOUT_MS)
    ).subscribe({
      next: res => this.applyAuth(res),
      error: () => {
        this.authChecked = true;
        this.isLoggedIn = false;
        this.authError = 'Could not reach Django auth service.';
      }
    });
  }

  toggleMode() {
    this.isSignupMode = !this.isSignupMode;
    this.authError = '';
  }

  submitAuth() {
    if (this.isAuthBusy || !this.username.trim() || !this.password) return;
    this.isAuthBusy = true;
    this.authError = '';
    const endpoint = this.isSignupMode ? 'signup' : 'login';

    this.http.post<AuthResponse>(`${API}/auth/${endpoint}/`, {
      username: this.username.trim(),
      password: this.password
    }, this.httpOptions).pipe(timeout(AUTH_TIMEOUT_MS)).subscribe({
      next: res => {
        this.isAuthBusy = false;
        this.password = '';
        this.applyAuth(res);
      },
      error: err => {
        this.isAuthBusy = false;
        this.authError = err?.error?.error || 'Authentication failed.';
      }
    });
  }

  logout() {
    if (this.isGuestMode) {
      this.isLoggedIn = false;
      this.isGuestMode = false;
      this.currentUsername = '';
      return;
    }
    if (this.isAuthBusy) return;
    this.isAuthBusy = true;
    this.http.post<AuthResponse>(`${API}/auth/logout/`, {}, this.httpOptions).pipe(
      timeout(AUTH_TIMEOUT_MS)
    ).subscribe({
      next: res => {
        this.isAuthBusy = false;
        this.username = '';
        this.password = '';
        this.applyAuth(res);
      },
      error: () => {
        this.isAuthBusy = false;
        this.authError = 'Logout failed.';
      }
    });
  }

  private applyAuth(res: AuthResponse) {
    this.authChecked = true;
    this.isLoggedIn = !!res.authenticated;
    this.isGuestMode = false;
    this.currentUsername = res.user?.username || '';
    if (this.isLoggedIn) {
      this.username = this.currentUsername;
      this.authError = '';
    }
  }

  continueAsGuest() {
    this.isLoggedIn = true;
    this.isGuestMode = true;
    this.currentUsername = 'Guest';
    this.authError = '';
  }
}
