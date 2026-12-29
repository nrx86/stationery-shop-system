const passwordInput = document.getElementById("password");
const passwordToggle = document.getElementById("toggle-password");
const loginForm = document.getElementById("login-form");

passwordToggle.addEventListener("click", () => {
  const reveal = passwordInput.type === "password";
  passwordInput.type = reveal ? "text" : "password";
  passwordToggle.setAttribute("aria-label", reveal ? "Hide password" : "Show password");
  passwordToggle.setAttribute("aria-pressed", String(reveal));
  passwordToggle.title = reveal ? "Hide password" : "Show password";
  passwordToggle.querySelector("svg").innerHTML = reveal
    ? '<path d="M3 3l18 18"></path><path d="M10.6 10.6a2 2 0 0 0 2.8 2.8"></path><path d="M9.9 5.2A10.8 10.8 0 0 1 12 5c6.4 0 10 7 10 7a16 16 0 0 1-3.1 3.8"></path><path d="M6.2 6.2C3.5 8 2 12 2 12s3.6 7 10 7a10 10 0 0 0 4-.8"></path>'
    : '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z"></path><circle cx="12" cy="12" r="3"></circle>';
});

loginForm.addEventListener("submit", async event => {
  event.preventDefault();
  const form = new FormData(loginForm);
  const message = document.getElementById("login-message");
  const button = document.getElementById("login-submit");
  button.disabled = true;
  button.textContent = "Checking…";
  message.textContent = "";

  try {
    const response = await fetch(loginForm.dataset.loginUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": loginForm.dataset.csrf },
      body: JSON.stringify({
        username: form.get("username"),
        password: form.get("password")
      })
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Unable to sign in.");
    window.location.assign(loginForm.dataset.homeUrl);
  } catch (error) {
    message.textContent = error.message;
    button.disabled = false;
    button.textContent = "Sign in";
  }
});
