import { useState } from "react";
import { ApiError, loginUser } from "../api/auth.js";
import PasswordInput from "./PasswordInput.jsx";

export default function LoginForm({ onSuccess }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [remember, setRemember] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setFieldErrors({});

    const trimmed = username.trim();
    const nextErrors = {};
    if (!trimmed) {
      nextErrors.username = "Enter your username or email address.";
    }
    if (!password) {
      nextErrors.password = "Enter your password.";
    }

    if (Object.keys(nextErrors).length > 0) {
      setFieldErrors(nextErrors);
      return;
    }

    setSubmitting(true);
    try {
      const result = await loginUser({ username: trimmed, password, remember });
      onSuccess(result);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
        setFieldErrors(err.fieldErrors);
      } else {
        setError(
          "Unable to reach the server. Make sure the Django backend is running."
        );
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="auth-form" onSubmit={handleSubmit} noValidate>
      <div className="form-header">
        <span className="role-badge role-badge-cashier">
          POS &amp; Operations Portal
        </span>
        <h1>Sign in</h1>
        <p>
          Enter your credentials to verify your account and open your workspace.
        </p>
      </div>

      {error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}

      <div className="field">
        <label htmlFor="login-username" className="field-label">
          Username or email
        </label>
        <input
          id="login-username"
          type="text"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          placeholder="username or email@example.com"
          autoComplete="username"
          disabled={submitting}
          className={`input ${fieldErrors.username ? "has-error" : ""}`}
          aria-invalid={Boolean(fieldErrors.username)}
        />
        {fieldErrors.username && (
          <p className="field-error">{fieldErrors.username}</p>
        )}
      </div>

      <PasswordInput
        id="login-password"
        label="Password"
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        autoComplete="current-password"
        disabled={submitting}
        error={fieldErrors.password}
      />

      <label className="checkbox-row">
        <input
          type="checkbox"
          checked={remember}
          onChange={(e) => setRemember(e.target.checked)}
          disabled={submitting}
        />
        <span>Keep me signed in</span>
      </label>

      <button type="submit" className="btn btn-primary" disabled={submitting}>
        {submitting ? <span className="spinner" aria-hidden="true" /> : null}
        {submitting ? "Verifying credentials..." : "Sign in"}
      </button>

      <p className="security-note">
        Cashier accounts redirect to the Cashier Terminal; staff accounts
        redirect to the Admin Console.
      </p>
    </form>
  );
}
