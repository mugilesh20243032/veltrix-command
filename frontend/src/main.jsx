import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';

import './styles/tokens.css';
import './styles/animations.css';
import './styles/globals.css';
import './styles/layout.css';
import './styles/components.css';
import './styles/command.css';
import './styles/agents.css';
import './styles/telemetry.css';
import './styles/tasks.css';

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
