
import { useEffect, useState } from "react";
import "./App.css";

function App() {
  const [backendStatus, setBackendStatus] = useState("Checking...");
  const [error, setError] = useState("");

  useEffect(() => {
    fetch("http://127.0.0.1:8000/health")
      .then((response) => {
        if (!response.ok) {
          throw new Error("Backend request failed");
        }
        return response.json();
      })
      .then((data) => {
        setBackendStatus(data.status);
      })
      .catch((err) => {
        setError(err.message);
        setBackendStatus("Disconnected");
      });
  }, []);

  return (
    <div className="app">
      <h1>AI Website Accessibility Auditor</h1>

      <p>
        Helping developers build more accessible websites.
      </p>

      <div className="status">
        <h2>Backend Connection</h2>
        <p>Status: {backendStatus}</p>
        {error && <p>{error}</p>}
      </div>
    </div>
  );
}

export default App;
