import React, { useEffect, useRef, useState } from "react";
import { BotIcon, MicIcon, MicOffIcon, SendIcon } from "../Icons";

function detectCategoryFromText(text) {
  const lower = text.toLowerCase();
  if (
    lower.includes("transformer") ||
    lower.includes("blast") ||
    lower.includes("spark") ||
    lower.includes("smoke") ||
    lower.includes("burn") ||
    lower.includes("feeder")
  ) {
    return "Transformer Issue";
  }
  if (
    lower.includes("voltage") ||
    lower.includes("fluctuat") ||
    lower.includes("dim") ||
    lower.includes("flicker") ||
    lower.includes("high voltage") ||
    lower.includes("low voltage")
  ) {
    return "Voltage Fluctuation";
  }
  if (
    lower.includes("power failure") ||
    lower.includes("no power") ||
    lower.includes("blackout") ||
    lower.includes("outage") ||
    lower.includes("cut") ||
    lower.includes("trip") ||
    lower.includes("no electricity")
  ) {
    return "Power Failure";
  }
  return "Power Failure";
}

function extractLocationHint(text, fallbackAddress) {
  const match = text.match(/(?:near|at|in|around)\s+([a-zA-Z0-9\s,.-]{4,45})/i);
  if (match && match[1]) {
    return match[1].trim().replace(/[.,]+$/, "");
  }
  return fallbackAddress;
}

export function ComplaintBot({ customerAddress, onApplyToForm }) {
  const [messages, setMessages] = useState([
    {
      id: "welcome",
      sender: "bot",
      text: "Hi! I am VidyutSaathi Bot. Tap the mic to speak your electricity complaint (Speech-to-Text) or type it below, and I will auto-fill the complaint form for you.",
    },
  ]);
  const [inputText, setInputText] = useState("");
  const [isListening, setIsListening] = useState(false);
  const [interimText, setInterimText] = useState("");
  const [speechSupported] = useState(
    () =>
      typeof window !== "undefined" &&
      Boolean(window.SpeechRecognition || window.webkitSpeechRecognition)
  );

  const recognitionRef = useRef(null);
  const messagesEndRef = useRef(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, interimText]);

  useEffect(() => {
    return () => {
      if (recognitionRef.current) {
        try {
          recognitionRef.current.stop();
        } catch {
          // ignore
        }
      }
    };
  }, []);

  const processUserUtterance = (rawText) => {
    const clean = rawText.trim();
    if (!clean) return;

    const detectedCategory = detectCategoryFromText(clean);
    const detectedLocation = extractLocationHint(clean, customerAddress);

    onApplyToForm({
      category: detectedCategory,
      description: clean,
      location: detectedLocation,
    });

    setMessages((prev) => [
      ...prev,
      { id: `u-${Date.now()}`, sender: "user", text: clean },
      {
        id: `b-${Date.now() + 1}`,
        sender: "bot",
        text: `Got it! I detected "${detectedCategory}" and auto-filled your Complaint Form (Location: ${detectedLocation}). Please review and click "Submit Complaint".`,
      },
    ]);
  };

  const toggleListening = () => {
    if (!speechSupported) {
      setMessages((prev) => [
        ...prev,
        {
          id: `b-${Date.now()}`,
          sender: "bot",
          text: "Speech-to-Text is not supported in this browser. Please use Chrome/Edge or type your complaint below.",
        },
      ]);
      return;
    }

    if (isListening && recognitionRef.current) {
      recognitionRef.current.stop();
      setIsListening(false);
      return;
    }

    const SpeechRecognition =
      window.SpeechRecognition || window.webkitSpeechRecognition;
    const recognition = new SpeechRecognition();
    recognition.lang = "en-IN";
    recognition.interimResults = true;
    recognition.continuous = false;

    recognition.onstart = () => {
      setIsListening(true);
      setInterimText("");
    };

    recognition.onresult = (event) => {
      let interim = "";
      let finalTranscript = "";
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const transcript = event.results[i][0].transcript;
        if (event.results[i].isFinal) {
          finalTranscript += transcript;
        } else {
          interim += transcript;
        }
      }
      setInterimText(interim);
      if (finalTranscript.trim()) {
        setInterimText("");
        processUserUtterance(finalTranscript);
      }
    };

    recognition.onerror = (event) => {
      setIsListening(false);
      setInterimText("");
      setMessages((prev) => [
        ...prev,
        {
          id: `b-${Date.now()}`,
          sender: "bot",
          text: `Voice input error (${event.error}). Please check microphone permission or type your issue below.`,
        },
      ]);
    };

    recognition.onend = () => {
      setIsListening(false);
      setInterimText("");
    };

    recognitionRef.current = recognition;
    recognition.start();
  };

  const handleSendText = (e) => {
    e.preventDefault();
    if (!inputText.trim()) return;
    processUserUtterance(inputText);
    setInputText("");
  };

  return (
    <aside className="bot-box" aria-label="VidyutSaathi Speech-to-Text Complaint Assistant">
      <div className="bot-header">
        <div className="bot-title-group">
          <span className="bot-avatar" aria-hidden="true">
            <BotIcon size={20} />
          </span>
          <div>
            <h3>VidyutSaathi Voice Bot</h3>
            <p>Speak or type to auto-fill your complaint</p>
          </div>
        </div>
        <span className={`bot-status-pill ${isListening ? "listening" : ""}`}>
          {isListening ? "Listening..." : speechSupported ? "Voice Ready" : "Text Mode"}
        </span>
      </div>

      <div className="bot-messages">
        {messages.map((m) => (
          <div key={m.id} className={`bot-msg ${m.sender}`}>
            {m.text}
          </div>
        ))}
        {interimText && (
          <div className="bot-msg user interim">“{interimText}...”</div>
        )}
        <div ref={messagesEndRef} />
      </div>

      <form className="bot-controls" onSubmit={handleSendText}>
        <button
          type="button"
          className={`bot-mic-btn ${isListening ? "active" : ""}`}
          onClick={toggleListening}
          title={isListening ? "Stop listening" : "Start Speech-to-Text"}
          aria-label={isListening ? "Stop voice input" : "Start voice input"}
        >
          {isListening ? <MicOffIcon size={18} /> : <MicIcon size={18} />}
        </button>

        <input
          type="text"
          className="control bot-input"
          placeholder="Or type e.g. 'Power failure near Sector 14'..."
          value={inputText}
          onChange={(e) => setInputText(e.target.value)}
        />

        <button type="submit" className="btn btn-primary btn-sm" aria-label="Send to bot">
          <SendIcon size={15} />
        </button>
      </form>
    </aside>
  );
}
