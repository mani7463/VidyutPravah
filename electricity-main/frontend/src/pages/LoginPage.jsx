import React, { useEffect, useRef, useState } from "react";
import { ROLE_META } from "../constants/config";
import { AuthService } from "../services/authService";
import {
  BrandBoltIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  EyeIcon,
  EyeOffIcon,
  LockIcon,
  MailIcon,
  RoleIcon,
} from "../components/Icons";

export function LoginPage({ onLoginSuccess }) {
  const [selectedRole, setSelectedRole] = useState(null);
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [fieldErrors, setFieldErrors] = useState({ identifier: "", password: "" });
  const [bannerError, setBannerError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const identifierRef = useRef(null);

  useEffect(() => {
    if (selectedRole && identifierRef.current) {
      identifierRef.current.focus();
    }
  }, [selectedRole]);

  const handleSelectRole = (role) => {
    setSelectedRole(role);
    setIdentifier("");
    setPassword("");
    setShowPassword(false);
    setFieldErrors({ identifier: "", password: "" });
    setBannerError("");
  };

  const handleBack = () => {
    setSelectedRole(null);
    setIdentifier("");
    setPassword("");
    setFieldErrors({ identifier: "", password: "" });
    setBannerError("");
  };

  const handleAutoFill = () => {
    if (!selectedRole) return;
    const meta = ROLE_META[selectedRole];
    setIdentifier(meta.demoUser);
    setPassword(meta.demoPass);
    setFieldErrors({ identifier: "", password: "" });
    setBannerError("");
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!selectedRole) return;
    const idVal = identifier.trim();
    const errors = { identifier: "", password: "" };
    if (!idVal) errors.identifier = `Please enter your ${ROLE_META[selectedRole].idLabel}.`;
    if (!password) errors.password = "Please enter your password.";
    if (errors.identifier || errors.password) {
      setFieldErrors(errors);
      return;
    }

    setBannerError("");
    setIsSubmitting(true);
    try {
      const session = await AuthService.login(selectedRole, idVal, password);
      onLoginSuccess(session, ROLE_META[selectedRole].label);
    } catch (err) {
      setBannerError(err.message || "Invalid credentials.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const activeMeta = selectedRole ? ROLE_META[selectedRole] : null;

  return (
    <div className="auth-shell">
      <main className="login-card" aria-label="VidyutPravah Login">
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">
            <BrandBoltIcon size={24} />
          </div>
          <div className="brand-name">
            Vidyut<span className="ai-accent">Pravah</span>
          </div>
        </div>

        {!selectedRole ? (
          <section className="view-anim">
            <div className="auth-header">
              <h1>Smart Grid Assistant</h1>
              <p>PostgreSQL · Multi-Agent ML · Centralized Multilingual RAG</p>
            </div>

            <div className="role-list" role="group" aria-label="Select login role">
              {Object.entries(ROLE_META).map(([roleKey, meta]) => (
                <button
                  key={roleKey}
                  type="button"
                  className="role-btn"
                  onClick={() => handleSelectRole(roleKey)}
                >
                  <span className="role-icon" aria-hidden="true">
                    <RoleIcon role={roleKey} size={24} />
                  </span>
                  <span className="role-label">{meta.label}</span>
                  <span className="role-chevron" aria-hidden="true">
                    <ChevronRightIcon size={20} />
                  </span>
                </button>
              ))}
            </div>
          </section>
        ) : (
          <section className="view-anim">
            <div className="form-topbar">
              <button type="button" className="back-btn" onClick={handleBack}>
                <ChevronLeftIcon size={18} />
                Back
              </button>
              <span className="role-badge">
                <RoleIcon role={selectedRole} size={15} />
                <span>{activeMeta.label}</span>
              </span>
            </div>

            <div className="form-heading">
              <h2>{activeMeta.title}</h2>
              <p>{activeMeta.subtitle}</p>
            </div>

            <div className="demo-credentials">
              <div>
                <strong>Seeded Account (scrypt-hashed in PostgreSQL):</strong>
                <br />
                <code>{activeMeta.demoUser}</code> / <code>{activeMeta.demoPass}</code>
              </div>
              <button type="button" className="demo-fill-btn" onClick={handleAutoFill}>
                Auto-fill
              </button>
            </div>

            {bannerError && (
              <div className="banner error visible" role="alert">
                {bannerError}
              </div>
            )}

            <form onSubmit={handleSubmit} noValidate>
              <div className="form-group">
                <label htmlFor="loginIdentifier">{activeMeta.idLabel}</label>
                <div className="input-wrap">
                  <span className="input-icon" aria-hidden="true">
                    <MailIcon size={18} />
                  </span>
                  <input
                    ref={identifierRef}
                    type="text"
                    id="loginIdentifier"
                    className="control with-icon"
                    placeholder={activeMeta.idPlaceholder}
                    autoComplete="username"
                    value={identifier}
                    onChange={(e) => {
                      setIdentifier(e.target.value);
                      if (fieldErrors.identifier) setFieldErrors((p) => ({ ...p, identifier: "" }));
                      if (bannerError) setBannerError("");
                    }}
                  />
                </div>
                {fieldErrors.identifier && <p className="field-error visible">{fieldErrors.identifier}</p>}
              </div>

              <div className="form-group">
                <label htmlFor="loginPassword">Password</label>
                <div className="input-wrap">
                  <span className="input-icon" aria-hidden="true">
                    <LockIcon size={18} />
                  </span>
                  <input
                    type={showPassword ? "text" : "password"}
                    id="loginPassword"
                    className="control with-icon with-toggle"
                    placeholder="Enter password"
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => {
                      setPassword(e.target.value);
                      if (fieldErrors.password) setFieldErrors((p) => ({ ...p, password: "" }));
                      if (bannerError) setBannerError("");
                    }}
                  />
                  <button
                    type="button"
                    className="toggle-password"
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    onClick={() => setShowPassword((prev) => !prev)}
                  >
                    {showPassword ? <EyeOffIcon size={18} /> : <EyeIcon size={18} />}
                  </button>
                </div>
                {fieldErrors.password && <p className="field-error visible">{fieldErrors.password}</p>}
              </div>

              <button
                type="submit"
                className={`btn btn-primary btn-block ${isSubmitting ? "loading" : ""}`}
                disabled={isSubmitting}
              >
                <span className="spinner" aria-hidden="true" />
                <span>{isSubmitting ? "Authenticating..." : `Login as ${activeMeta.label}`}</span>
              </button>
            </form>

            <p className="demo-footnote">
              Connected to FastAPI Main Gateway (:8000) · JWT session · Shared demo password hashed in PostgreSQL.
            </p>
          </section>
        )}
      </main>
    </div>
  );
}
