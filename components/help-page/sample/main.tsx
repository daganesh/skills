import { createRoot } from 'react-dom/client';
import '../src/help.css';
import './tokens.css';
import { ExampleHost } from './ExampleHost.tsx';

const root = document.getElementById('root');
if (root !== null) createRoot(root).render(<ExampleHost />);
