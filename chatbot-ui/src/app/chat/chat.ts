import { Component, OnInit, OnDestroy, AfterViewChecked, ElementRef, ViewChild } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient, HttpClientModule } from '@angular/common/http';
import { timeout, catchError, of, Subject, Subscription } from 'rxjs';
import { debounceTime, distinctUntilChanged } from 'rxjs/operators';
import { environment } from '../../environments/environment';
import { marked } from 'marked';
import { markedHighlight } from 'marked-highlight';
import hljs from 'highlight.js';

const API = environment.apiUrl;
const HTTP_TIMEOUT_MS = 60000;
const QUICK_HTTP_TIMEOUT_MS = 15000;
const MAX_MESSAGE_LENGTH = 4000;
const REQUEST_DEBOUNCE_MS = 300;
let markdownConfigured = false;

interface ChatMessage {
  id?: number;
  text: string;
  sender: string;
}

@Component({
  selector: 'app-chat',
  standalone: true,
  imports: [CommonModule, FormsModule, HttpClientModule],
  templateUrl: './chat.html',
  styleUrls: ['./chat.css', './markdown.css']
})
export class Chat implements OnInit, OnDestroy, AfterViewChecked {
  @ViewChild('chatBox') private chatBox!: ElementRef;

  messages: ChatMessage[] = [];
  conversations: any[] = [];
  userInput = '';
  currentConversationId: number | null = null;
  isSending = false;
  isCreatingConversation = false;
  isRegenerating = false;
  editingMessageId: number | null = null;
  editDraft = '';
  connectionStatus = 'Checking...';
  statusLevel: 'ok' | 'degraded' | 'offline' = 'offline';
  errorBanner = '';
  loadingStatus = 'Thinking...';
  searchQuery = '';
  searchSubject = new Subject<string>();

  private shouldScroll = false;
  private healthTimer: ReturnType<typeof setInterval> | null = null;
  private loadingTimers: ReturnType<typeof setTimeout>[] = [];
  private readonly httpOptions = { withCredentials: true };
  private pendingSendDebounce: ReturnType<typeof setTimeout> | null = null;
  private pendingEditDebounce: ReturnType<typeof setTimeout> | null = null;
  private pendingRetryDebounce: ReturnType<typeof setTimeout> | null = null;
  private pendingDeleteDebounce: ReturnType<typeof setTimeout> | null = null;
  private lastSuccessfulMessageId: number | null = null;
  private searchSub: Subscription | null = null;

  constructor(private http: HttpClient) {}

  get isBusy(): boolean {
    return this.isSending || this.isCreatingConversation || this.isRegenerating;
  }

  onSearchChange(query: string) {
    this.searchSubject.next(query);
  }

  titleContainsQuery(title: string): boolean {
    if (!this.searchQuery.trim()) return true;
    return title.toLowerCase().includes(this.searchQuery.toLowerCase().trim());
  }

  highlightMatch(title: string): string {
    if (!this.searchQuery.trim()) return this.escapeHtml(title);
    
    const escapedTitle = this.escapeHtml(title);
    const escapedQuery = this.escapeHtml(this.searchQuery.trim());
    
    // Safely replace matched segments with a highlighted span
    const regex = new RegExp(`(${this.escapeRegExp(escapedQuery)})`, 'gi');
    return escapedTitle.replace(regex, '<span class="match-highlight">$1</span>');
  }

  private escapeHtml(text: string): string {
    return text
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  }

  private escapeRegExp(text: string): string {
    return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  }

  ngOnInit() {
    this.configureMarkdown();
    this.loadConversations();
    this.checkBackendHealth();
    this.healthTimer = setInterval(() => this.checkBackendHealth(), 30000);

    this.searchSub = this.searchSubject.pipe(
      debounceTime(400),
      distinctUntilChanged()
    ).subscribe(query => {
      this.loadConversations(query);
    });
  }

  private configureMarkdown() {
    if (markdownConfigured) return;
    markdownConfigured = true;
    marked.use(markedHighlight({
      langPrefix: 'hljs language-',
      highlight(code, lang) {
        const language = hljs.getLanguage(lang) ? lang : 'plaintext';
        return hljs.highlight(code, { language }).value;
      }
    }));
    
    marked.setOptions({
      breaks: true,
      gfm: true
    });
  }

  ngOnDestroy() {
    if (this.healthTimer) {
      clearInterval(this.healthTimer);
    }
    this.searchSub?.unsubscribe();
    this.stopLoadingCycle();
    this.clearPendingDebounces();
  }

  private clearPendingDebounces() {
    if (this.pendingSendDebounce) clearTimeout(this.pendingSendDebounce);
    if (this.pendingEditDebounce) clearTimeout(this.pendingEditDebounce);
    if (this.pendingRetryDebounce) clearTimeout(this.pendingRetryDebounce);
    if (this.pendingDeleteDebounce) clearTimeout(this.pendingDeleteDebounce);
  }

  private startLoadingCycle() {
    this.stopLoadingCycle();
    this.loadingStatus = 'Thinking...';
    const stages = [
      { delay: 8000,  text: 'Processing...' },
      { delay: 18000, text: 'Finding best provider...' },
      { delay: 28000, text: 'Switching AI provider...' },
      { delay: 42000, text: 'Almost there...' },
    ];
    stages.forEach(stage => {
      const t = setTimeout(() => { this.loadingStatus = stage.text; }, stage.delay);
      this.loadingTimers.push(t);
    });
  }

  private stopLoadingCycle() {
    this.loadingTimers.forEach(t => clearTimeout(t));
    this.loadingTimers = [];
    this.loadingStatus = 'Thinking...';
  }

  ngAfterViewChecked() {
    if (this.shouldScroll) {
      this.scrollToBottom();
      this.shouldScroll = false;
    }
  }

  isSystemMessage(msg: ChatMessage): boolean {
    return msg.text.startsWith('SYSTEM_ERROR');
  }

  displayMessageText(msg: ChatMessage): string {
    if (!this.isSystemMessage(msg)) return msg.text;

    const details = msg.text.replace(/^SYSTEM_ERROR:\s*/i, '').trim().toLowerCase();
    if (details.includes('quota') || details.includes('429') || details.includes('rate limit')) {
      return 'AI temporarily unavailable due to high server load across all providers.';
    }
    if (details.includes('timed out') || details.includes('timeout')) {
      return 'AI temporarily unavailable. The fallback service timed out.';
    }
    if (details.includes('connection')) {
      return 'AI temporarily unavailable. The fallback service appears offline.';
    }
    return 'AI temporarily unavailable due to an unexpected error.';
  }

  hasSystemErrorAtEnd(): boolean {
    const last = this.messages[this.messages.length - 1];
    return !!last && last.sender === 'bot' && this.isSystemMessage(last);
  }

  renderMarkdown(text: string): string {
    try {
      return marked.parse(text) as string;
    } catch (e) {
      return text;
    }
  }

  checkBackendHealth() {
    this.http.get<any>(`${API}/health/`, this.httpOptions).pipe(
      timeout(10000),
      catchError(() => of(null))
    ).subscribe(res => {
      if (!res) {
        this.statusLevel = 'offline';
        this.connectionStatus = 'Backend offline';
        return;
      }
      const db = res.checks?.database === 'ok';
      const checks: Record<string, string> = res.checks || {};
      const ready = Object.keys(checks).filter(k => k !== 'django' && k !== 'database' && checks[k] === 'ok');
      if (db && ready.length) {
        this.statusLevel = 'ok';
        this.connectionStatus = `AI ready (${ready.join(', ')})`;
      } else if (db) {
        this.statusLevel = 'degraded';
        this.connectionStatus = 'DB ok - AI offline';
      } else {
        this.statusLevel = 'offline';
        this.connectionStatus = 'Database error';
      }
    });
  }

  private syncMessagesFromServer(data: ChatMessage[]) {
    this.messages = data;
    this.shouldScroll = true;
  }

  private applyDataShield(text: string): string {
    const emailRegex = /[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,4}/gi;
    const phoneRegex = /(\+?\d{1,3}[- ]?)?\d{10}/g;
    return text.replace(emailRegex, '[REDACTED]').replace(phoneRegex, '[REDACTED]');
  }

  loadConversations(query: string = '') {
    const url = query.trim() ? `${API}/conversations/?q=${encodeURIComponent(query.trim())}` : `${API}/conversations/`;
    this.http.get<any[]>(url, this.httpOptions).pipe(
      timeout(QUICK_HTTP_TIMEOUT_MS)
    ).subscribe({
      next: data => (this.conversations = data),
      error: err => {
        if (!err?.status) {
          this.statusLevel = 'offline';
          this.connectionStatus = 'Backend offline';
        } else {
          this.errorBanner = `Could not load chats (server error ${err.status}).`;
        }
      }
    });
  }

  newChat() {
    if (this.isBusy) return;
    this.currentConversationId = null;
    this.messages = [];
    this.cancelEdit();
    this.errorBanner = '';
  }

  renameConversation(conv: any, event: Event) {
    event.stopPropagation();
    if (this.isBusy) return;
    const title = prompt('Rename chat:', conv.title);
    if (!title?.trim()) return;
    this.http.put(`${API}/conversation/rename/${conv.id}/`, { title: title.trim() }, this.httpOptions).pipe(
      timeout(QUICK_HTTP_TIMEOUT_MS)
    ).subscribe({
      next: () => this.loadConversations(),
      error: () => this.errorBanner = 'Rename failed.'
    });
  }

  deleteConversation(conv: any, event: Event) {
    event.stopPropagation();
    if (this.isBusy) return;
    if (!confirm(`Delete chat "${conv.title}"?`)) return;
    this.http.delete(`${API}/conversation/delete/${conv.id}/`, this.httpOptions).pipe(
      timeout(QUICK_HTTP_TIMEOUT_MS)
    ).subscribe({
      next: () => {
        if (this.currentConversationId === conv.id) {
          this.currentConversationId = null;
          this.messages = [];
        }
        this.loadConversations();
      },
      error: () => this.errorBanner = 'Delete chat failed.'
    });
  }

  loadChat(id: number) {
    if (this.isBusy) return;
    this.currentConversationId = id;
    this.cancelEdit();
    this.errorBanner = '';
    this.http.get<ChatMessage[]>(`${API}/messages/${id}/`, this.httpOptions).pipe(
      timeout(QUICK_HTTP_TIMEOUT_MS)
    ).subscribe({
      next: data => {
        if (this.currentConversationId === id) this.syncMessagesFromServer(data);
      },
      error: () => this.errorBanner = 'Could not load messages.'
    });
  }

  sendMessage() {
    const text = this.userInput.trim();
    if (!text || this.isBusy) return;

    if (text.length > MAX_MESSAGE_LENGTH) {
      this.errorBanner = `Message too long. Keep it under ${MAX_MESSAGE_LENGTH} characters.`;
      return;
    }

    // Debounce rapid clicks
    if (this.pendingSendDebounce) {
      clearTimeout(this.pendingSendDebounce);
    }

    this.pendingSendDebounce = setTimeout(() => {
      this.pendingSendDebounce = null;
      this._executeSendFlow();
    }, REQUEST_DEBOUNCE_MS);
  }

  private _executeSendFlow() {
    if (!this.currentConversationId) {
      this.isCreatingConversation = true;
      this.isSending = true;
      this.errorBanner = '';
      this.http.post<any>(`${API}/conversation/create/`, {}, this.httpOptions).pipe(
        timeout(QUICK_HTTP_TIMEOUT_MS)
      ).subscribe({
        next: res => {
          this.currentConversationId = res.id;
          this.loadConversations();
          this.isCreatingConversation = false;
          this.executeSend();
        },
        error: err => {
          this.errorBanner = !err?.status
            ? 'Backend offline - start Django on port 8000 (run START_NEXUS.bat).'
            : `Could not create chat (server error ${err.status}). Check Django and database connection.`;
          this.isCreatingConversation = false;
          this.isSending = false;
        }
      });
    } else {
      this.executeSend();
    }
  }

  private executeSend() {
    const secureText = this.applyDataShield(this.userInput.trim());
    const convId = this.currentConversationId;
    if (!secureText) {
      this.isSending = false;
      return;
    }
    if (secureText.length > MAX_MESSAGE_LENGTH) {
      this.errorBanner = `Message too long. Keep it under ${MAX_MESSAGE_LENGTH} characters.`;
      this.isSending = false;
      return;
    }
    this.userInput = '';
    this.isSending = true;
    this.errorBanner = '';
    this.cancelEdit();
    this.startLoadingCycle();

    this.http.post<any>(`${API}/chat/`, {
      message: secureText,
      conversation_id: this.currentConversationId
    }, this.httpOptions).pipe(timeout(HTTP_TIMEOUT_MS)).subscribe({
      next: (res) => {
        if (res.new_title) this.loadConversations();
        if (res.messages && this.currentConversationId === convId) this.syncMessagesFromServer(res.messages);
        this.stopLoadingCycle();
        this.isSending = false;
      },
      error: err => {
        this.stopLoadingCycle();
        this.isSending = false;
        if (this.currentConversationId) this.loadChat(this.currentConversationId);
        this.errorBanner = !err?.status
          ? (err?.name === 'TimeoutError'
            ? 'The AI took too long to answer. Please retry.'
            : 'Send failed - backend not reachable. Is Django running on port 8000?')
          : `Send failed (server error ${err.status}). Please try again.`;
      }
    });
  }

  retryAfterError() {
    const lastUser = [...this.messages].reverse().find(m => m.sender === 'user' && m.id);
    if (!lastUser?.id || this.isBusy) return;

    // Debounce retry clicks
    if (this.pendingRetryDebounce) {
      clearTimeout(this.pendingRetryDebounce);
    }

    this.pendingRetryDebounce = setTimeout(() => {
      this.pendingRetryDebounce = null;
      this.isRegenerating = true;
      this.errorBanner = '';
      this.startLoadingCycle();
      this.http.put<any>(`${API}/update/${lastUser.id}/`, { text: lastUser.text }, this.httpOptions).pipe(
        timeout(HTTP_TIMEOUT_MS)
      ).subscribe({
        next: res => {
          if (res.messages) this.syncMessagesFromServer(res.messages);
          this.stopLoadingCycle();
          this.isRegenerating = false;
        },
        error: () => {
          this.stopLoadingCycle();
          this.errorBanner = 'Retry failed - check AI services and try again.';
          this.isRegenerating = false;
        }
      });
    }, REQUEST_DEBOUNCE_MS);
  }

  startEdit(msg: ChatMessage) {
    if (!msg.id || this.isBusy) return;
    this.editingMessageId = msg.id;
    this.editDraft = msg.text;
  }

  cancelEdit() {
    if (this.pendingEditDebounce) {
      clearTimeout(this.pendingEditDebounce);
      this.pendingEditDebounce = null;
    }
    this.editingMessageId = null;
    this.editDraft = '';
  }

  saveEdit(msg: ChatMessage) {
    if (!msg.id || !this.editDraft.trim() || this.isBusy) return;
    if (this.editDraft.trim().length > MAX_MESSAGE_LENGTH) {
      this.errorBanner = `Edited message too long. Keep it under ${MAX_MESSAGE_LENGTH} characters.`;
      return;
    }

    const editedText = this.applyDataShield(this.editDraft.trim());
    const convId = this.currentConversationId;

    // Debounce edit saves
    if (this.pendingEditDebounce) {
      clearTimeout(this.pendingEditDebounce);
    }

    this.pendingEditDebounce = setTimeout(() => {
      this.pendingEditDebounce = null;
      this.isRegenerating = true;
      this.errorBanner = '';
      this.startLoadingCycle();
      this.http.put<any>(`${API}/update/${msg.id}/`, { text: editedText }, this.httpOptions).pipe(
        timeout(HTTP_TIMEOUT_MS)
      ).subscribe({
        next: (res) => {
          this.cancelEdit();
          if (res.messages && this.currentConversationId === convId) this.syncMessagesFromServer(res.messages);
          this.stopLoadingCycle();
          this.isRegenerating = false;
        },
        error: () => {
          this.stopLoadingCycle();
          this.errorBanner = 'Edit failed - check AI services and try again.';
          this.isRegenerating = false;
        }
      });
    }, REQUEST_DEBOUNCE_MS);
  }

  onEditKeydown(event: KeyboardEvent, msg: ChatMessage) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      this.saveEdit(msg);
    }
    if (event.key === 'Escape') this.cancelEdit();
  }

  deleteMessage(msg: ChatMessage) {
    if (!msg.id || this.isBusy) return;
    if (!confirm('Delete this message and all messages after it?')) return;

    // Debounce delete clicks
    if (this.pendingDeleteDebounce) {
      clearTimeout(this.pendingDeleteDebounce);
    }

    this.pendingDeleteDebounce = setTimeout(() => {
      this.pendingDeleteDebounce = null;
      this.isRegenerating = true;
      this.http.delete<any>(`${API}/delete/${msg.id}/`, this.httpOptions).pipe(timeout(HTTP_TIMEOUT_MS)).subscribe({
        next: (res) => {
          if (res.messages) this.syncMessagesFromServer(res.messages);
          this.isRegenerating = false;
        },
        error: () => {
          this.errorBanner = 'Delete failed - check AI services and try again.';
          this.isRegenerating = false;
        }
      });
    }, REQUEST_DEBOUNCE_MS);
  }

  private scrollToBottom() {
    if (this.chatBox?.nativeElement) {
      const el = this.chatBox.nativeElement;
      el.scrollTop = el.scrollHeight;
    }
  }
}
