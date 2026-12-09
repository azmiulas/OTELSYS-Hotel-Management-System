const emailButton = document.querySelector("[data-card-email]");
const emailMessage = document.querySelector("[data-card-email-message]");
const emailText = document.querySelector("[data-card-email-text]");
const emailFallback = document.querySelector("[data-card-email-fallback]");

emailButton.addEventListener("click", async () => {
  emailButton.disabled = true;
  emailMessage.hidden = true;
  emailFallback.hidden = true;
  try {
    const response = await fetch(emailButton.dataset.pdfUrl, { credentials: "same-origin" });
    if (response.status === 422) {
      emailText.textContent = await response.text();
      return;
    }
    if (!response.ok || !response.headers.get("content-type")?.startsWith("application/pdf")) {
      throw new Error("PDF download failed");
    }
    const pdf = await response.blob();
    const url = URL.createObjectURL(pdf);
    const link = document.createElement("a");
    link.href = url;
    link.download = "registration-card.pdf";
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
    emailText.textContent = emailButton.dataset.success;
    emailFallback.hidden = false;
    window.location.href = emailFallback.href;
  } catch (error) {
    console.error(error);
    emailText.textContent = emailButton.dataset.error;
  } finally {
    emailMessage.hidden = false;
    emailButton.disabled = false;
  }
});
