import { Term } from "xterm";
import "xterm/css/xterm.css";
import { useRef, useEffect, useState } from "react";

export const TerminalFeature = () => {
  const termRef = useRef<Term>(null);
  const [output, setOutput] = useState("");
  const [history, setHistory] = useState([""]);
  const [historyIndex, setHistoryIndex] = useState(0);

  useEffect(() => {
    if (!termRef.current) return;

    // Initialize term
    termRef.current.loadTerminalDimensions();

    // Handle output
    termRef.current.onData((data) => {
      setOutput((prev) => prev + data);
    });

    // Handle resize
    window.addEventListener("resize", () => {
      termRef.current?.resetTerminal();
    });

    // Handle custom commands
    const handleInput = (input: string) => {
      termRef.current?.write(input + "\n");
      // Send to backend via IPC
      termRef.current?.proposeMatch("");
    };

    // Prevent form submission
    const form = document.querySelector("form");
    if (form) {
      form.addEventListener("submit", (e) => {
        e.preventDefault();
      });
    }
  }, []);

  return (
    <div className="terminal-feature min-h-screen bg-background text-foreground">
      <Term
        ref={termRef}
        cursorBlink={true}
        fontSize={14}
        theme={{
          background: "#0a0a0f",
          foreground: "#eaeaea",
          cursor: "#00d4aa",
          selection: "#2a2a3a",
        }}
      />
    </div>
  );
};