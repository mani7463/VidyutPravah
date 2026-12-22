import React from "react";

export function ToastContainer({ toasts }) {
  return (
    <div className="toast-container" aria-live="polite">
      {toasts.map((toast) => (
        <div key={toast.id} className={`toast ${toast.type || "success"}`}>
          <span>{toast.message}</span>
        </div>
      ))}
    </div>
  );
}
