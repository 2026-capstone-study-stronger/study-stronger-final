'use strict';

const account = document.querySelector('#account');
const active = document.querySelector('#active');
const signup = document.querySelector('#signup');
const login = document.querySelector('#login');
const signupTab = document.querySelector('#signup-tab');
const loginTab = document.querySelector('#login-tab');
const message = document.querySelector('#message');
const logout = document.querySelector('#logout');

const notices = new Map([
  ['expired', '로그인이 만료됐어요. 다시 로그인해 주세요.'],
  ['connection', '앱에 연결하지 못했어요. 잠시 뒤 다시 열어 주세요.'],
  ['logout', '로그아웃을 확인하지 못했어요. 다시 시도해 주세요.'],
]);

function selectForm(isSignup) {
  signup.hidden = !isSignup;
  login.hidden = isSignup;
  signupTab.setAttribute('aria-pressed', String(isSignup));
  loginTab.setAttribute('aria-pressed', String(!isSignup));
  message.textContent = '';
}

signupTab.addEventListener('click', () => selectForm(true));
loginTab.addEventListener('click', () => selectForm(false));

const confirmPassword = signup.querySelector('#confirm-password');
const newPassword = signup.querySelector('#new-password');
for (const field of [confirmPassword, newPassword]) {
  field.addEventListener('input', () => confirmPassword.setCustomValidity(''));
}

async function authenticate(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const submit = form.querySelector('button[type=submit]');
  if (submit.disabled) return;
  if (form === signup && newPassword.value !== confirmPassword.value) {
    confirmPassword.setCustomValidity('비밀번호가 일치하지 않아요.');
    confirmPassword.reportValidity();
    return;
  }
  const fields = new FormData(form);
  const payload = { username: fields.get('username'), password: fields.get('password') };
  if (form === signup) {
    payload.inviteCode = fields.get('inviteCode');
    payload.nickname = fields.get('nickname');
    payload.noticeVersion = form.dataset.noticeVersion;
    payload.accepted = fields.has('accepted');
  }
  submit.disabled = true;
  message.textContent = '';
  try {
    const response = await fetch(form.action, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (response.ok) {
      form.reset();
      window.location.replace('/app/');
      return;
    }
    const body = await response.json().catch(() => ({}));
    message.textContent = typeof body.message === 'string'
      ? body.message : '요청을 처리하지 못했어요. 잠시 뒤 다시 시도해 주세요.';
  } catch {
    message.textContent = '서버에 연결하지 못했어요. 다시 시도해 주세요.';
  } finally {
    submit.disabled = false;
  }
}

signup.addEventListener('submit', authenticate);
login.addEventListener('submit', authenticate);

logout.addEventListener('click', async () => {
  logout.disabled = true;
  try {
    const response = await fetch('/beta-auth/logout', { method: 'POST', credentials: 'same-origin' });
    if (!response.ok) throw new Error();
    window.location.replace('/');
  } catch {
    message.textContent = notices.get('logout');
    logout.disabled = false;
  }
});

async function restore() {
  const notice = new URLSearchParams(window.location.search).get('notice');
  if (notice === 'expired') selectForm(false);
  if (notices.has(notice)) message.textContent = notices.get(notice);
  try {
    const response = await fetch('/beta-auth/session', { credentials: 'same-origin', cache: 'no-store' });
    if (!response.ok) return;
    const session = await response.json();
    if (session.authenticated) {
      account.hidden = true;
      active.hidden = false;
      document.querySelector('.intro').hidden = true;
    }
  } catch {
    if (!message.textContent) message.textContent = notices.get('connection');
  }
}

restore();
