import React, { useState, useEffect, useRef } from 'react';
import axios from 'axios';
import { CheckCircle2, XCircle, Package, AlertTriangle, LogIn } from 'lucide-react';

// Configure Axios base URL
axios.defaults.baseURL = 'http://localhost:8000';

function App() {
  const [token, setToken] = useState(localStorage.getItem('access_token'));
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  
  const [sku, setSku] = useState('');
  const [status, setStatus] = useState('idle'); // idle, success, error
  const [message, setMessage] = useState('SCAN BARCODE NOW');
  const inputRef = useRef(null);

  // Auto-focus logic for scanner
  useEffect(() => {
    if (!token) return;
    
    const focusInput = () => {
      if (inputRef.current) {
        inputRef.current.focus();
      }
    };
    
    focusInput();
    window.addEventListener('click', focusInput);
    return () => window.removeEventListener('click', focusInput);
  }, [token, status]); // Re-focus when status changes back to idle

  const handleLogin = async (e) => {
    e.preventDefault();
    try {
      const res = await axios.post('/api/token/', { username, password });
      localStorage.setItem('access_token', res.data.access);
      setToken(res.data.access);
    } catch (err) {
      alert('Login Failed! Check username and password.');
    }
  };

  const handleLogout = () => {
    localStorage.removeItem('access_token');
    setToken(null);
  };

  const handleScan = async (e) => {
    e.preventDefault();
    if (!sku.trim()) return;

    const scannedCode = sku.trim().toUpperCase();
    
    try {
      // Connect to Django Backend to check stock level
      const res = await axios.get(`/api/inventory/stock-level/?sku=${scannedCode}`, {
        headers: { Authorization: `Bearer ${token}` }
      });
      
      setStatus('success');
      setMessage(`FOUND: ${res.data.current_stock} IN STOCK`);
      
    } catch (err) {
      setStatus('error');
      if (err.response && err.response.status === 404) {
        setMessage('UNKNOWN ITEM!');
      } else if (err.response && err.response.status === 401) {
        setMessage('SESSION EXPIRED!');
        setTimeout(handleLogout, 2000);
      } else {
        setMessage('SERVER ERROR!');
      }
    }
    
    setSku(''); // Clear input instantly

    // Reset UI to idle after 2.5 seconds
    setTimeout(() => {
      setStatus('idle');
      setMessage('SCAN NEXT ITEM');
    }, 2500);
  };

  // LOGIN SCREEN
  if (!token) {
    return (
      <div className="min-h-screen bg-gray-900 flex flex-col items-center justify-center p-4">
        <div className="bg-white p-10 rounded-2xl shadow-2xl w-full max-w-md">
          <div className="flex justify-center mb-6 text-blue-600">
            <Package size={60} />
          </div>
          <h1 className="text-3xl font-black text-center mb-8 uppercase">ERP Login</h1>
          <form onSubmit={handleLogin} className="flex flex-col gap-5">
            <input 
              type="text" placeholder="Username" 
              value={username} onChange={e => setUsername(e.target.value)}
              className="text-xl p-4 border-2 border-gray-300 rounded-xl focus:border-blue-500 outline-none" required
            />
            <input 
              type="password" placeholder="Password" 
              value={password} onChange={e => setPassword(e.target.value)}
              className="text-xl p-4 border-2 border-gray-300 rounded-xl focus:border-blue-500 outline-none" required
            />
            <button type="submit" className="bg-blue-600 text-white font-bold text-xl p-4 rounded-xl flex justify-center items-center gap-2 hover:bg-blue-700">
              <LogIn /> Login
            </button>
          </form>
        </div>
      </div>
    );
  }

  // SCANNER SCREEN
  return (
    <div className="min-h-screen bg-gray-100 flex flex-col items-center justify-center p-4 relative">
      <button onClick={handleLogout} className="absolute top-4 right-4 bg-gray-300 text-gray-800 px-4 py-2 rounded-lg font-bold">
        Logout
      </button>

      <div 
        className={`w-full max-w-2xl rounded-3xl shadow-2xl overflow-hidden transition-colors duration-300 ${
          status === 'idle' ? 'bg-blue-600' : 
          status === 'success' ? 'bg-green-500' : 'bg-red-600'
        }`}
      >
        <div className="p-12 flex flex-col items-center justify-center text-white text-center min-h-[300px]">
          {status === 'idle' && <Package size={120} className="mb-6 animate-bounce" />}
          {status === 'success' && <CheckCircle2 size={140} className="mb-6" />}
          {status === 'error' && <XCircle size={140} className="mb-6 animate-pulse" />}
          
          <h1 className="text-5xl md:text-6xl font-black uppercase tracking-wider mb-2 leading-tight">
            {message}
          </h1>
        </div>

        <div className="bg-white p-8">
          <form onSubmit={handleScan} className="flex flex-col gap-4">
            <label className="text-gray-500 font-bold text-2xl uppercase text-center">
              Scanner Input
            </label>
            <input
              ref={inputRef}
              type="text"
              value={sku}
              onChange={(e) => setSku(e.target.value)}
              placeholder="Waiting for scanner..."
              className="w-full text-4xl p-6 border-4 border-gray-300 rounded-2xl text-center focus:border-blue-500 focus:outline-none focus:ring-0 uppercase font-mono bg-gray-50"
              autoFocus
              autoComplete="off"
            />
            {status === 'error' && (
              <div className="flex items-center justify-center text-red-600 font-black text-3xl mt-4 bg-red-100 p-4 rounded-xl border-2 border-red-300">
                <AlertTriangle className="mr-3" size={50} />
                STOP! ITEM REJECTED
              </div>
            )}
          </form>
        </div>
      </div>
    </div>
  );
}

export default App;
