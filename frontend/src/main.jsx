import React from 'react';
import ReactDOM from 'react-dom/client';
import { Auth0Provider, useAuth0 } from '@auth0/auth0-react';
import { ConversationProvider } from '@elevenlabs/react';
import App from './app/WorkspaceApp';
import AuthSessionBoundary from './app/AuthSessionBoundary';
import {AUTH_SESSION_OPTIONS,clearAuthCache} from './app/authSession.mjs';
import { FinProvider } from './fin/FinProvider';
import AppErrorBoundary from './app/AppErrorBoundary';
import './app/styles/base.css';
import './mascot/fin-3d.css';
import './app/styles/layout.css';
import './app/styles/workspace.css';
import './app/styles/theme-voice.css';
import './app/styles/fin.css';
import './app/styles/intelligence.css';
import './app/styles/redesign.css';
import './app/styles/answer-r11.css';
import './app/styles/design-v2.css';
import './features/v1/v1.css';
import './app/styles/mobile-v2.css';
import './app/styles/mobile-v3.css';
import './features/v1/motionSetup.js';

const domain = import.meta.env.VITE_AUTH0_DOMAIN || '';
const clientId = import.meta.env.VITE_AUTH0_CLIENT_ID || '';
const audience = import.meta.env.VITE_AUTH0_AUDIENCE || '';
const authMode = String(import.meta.env.VITE_AUTH_MODE || 'auto').toLowerCase();
const placeholder = value => !value || /your[-_]|example\.com/i.test(String(value));
const authConfigured = authMode === 'auth0'
  ? (!placeholder(domain) && !placeholder(clientId))
  : authMode === 'local'
    ? false
    : (!placeholder(domain) && !placeholder(clientId));

function Auth0App() {
  const auth = useAuth0();
  const wrapped={...auth,isLocal:false,logout:options=>{clearAuthCache();return auth.logout(options);}};
  return <AuthSessionBoundary auth={wrapped}><App auth={wrapped}/></AuthSessionBoundary>;
}

const localAuth = {
  isAuthenticated: true,
  isLoading: false,
  isLocal: true,
  user: { name: 'Local Financial Analyst', email: 'local@findoc.dev' },
  getAccessTokenSilently: async () => null,
  loginWithRedirect: async () => {},
  logout: () => {},
};

const content = authConfigured ? (
  <Auth0Provider domain={domain} clientId={clientId} authorizationParams={{ redirect_uri: window.location.origin, audience }} {...AUTH_SESSION_OPTIONS}>
    <Auth0App />
  </Auth0Provider>
) : <App auth={localAuth} />;

// Mobile v3 boot animation (index.html): it leaves once React has mounted and its one pass has played.
function BootReady() {
  React.useEffect(() => { window.__fdMounted = true; window.dispatchEvent(new Event('findoc:mounted')); }, []);
  return null;
}

ReactDOM.createRoot(document.getElementById('root')).render(<AppErrorBoundary><ConversationProvider><FinProvider><BootReady/>{content}</FinProvider></ConversationProvider></AppErrorBoundary>);
