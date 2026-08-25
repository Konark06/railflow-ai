import { useEffect, useRef, useState } from "react";

const WS_URL = import.meta.env?.VITE_WS_URL || "ws://localhost:8000/ws/live";

/**
 * Subscribes to the RAILFLOW AI backend WebSocket and returns the latest
 * pipeline tick (train states, predictions, conflicts, recommendations).
 * Auto-reconnects with backoff if the connection drops.
 */
export function useLiveFeed() {
  const [data, setData] = useState(null);
  const [connected, setConnected] = useState(false);
  const retryDelay = useRef(1000);

  useEffect(() => {
    let ws;
    let closedByUnmount = false;

    function connect() {
      ws = new WebSocket(WS_URL);

      ws.onopen = () => {
        setConnected(true);
        retryDelay.current = 1000;
      };

      ws.onmessage = (event) => {
        try {
          const parsed = JSON.parse(event.data);
          setData(parsed);
        } catch (err) {
          console.error("Failed to parse live feed message", err);
        }
      };

      ws.onclose = () => {
        setConnected(false);
        if (!closedByUnmount) {
          setTimeout(connect, retryDelay.current);
          retryDelay.current = Math.min(retryDelay.current * 1.5, 15000);
        }
      };

      ws.onerror = () => {
        ws.close();
      };
    }

    connect();
    return () => {
      closedByUnmount = true;
      ws && ws.close();
    };
  }, []);

  return { data, connected };
}
