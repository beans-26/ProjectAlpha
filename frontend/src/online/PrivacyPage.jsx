import { useEffect, useState } from "react";
import { fetchOnlineMenu } from "../api/online.js";
import logoImg from "../assets/logo.jpg";
import "./online.css";

// Change this date whenever the wording below changes.
const LAST_UPDATED = "December 10, 2026";

/** Public privacy and cookie notice at /privacy. Describes what the ordering pages actually do. */
export default function PrivacyPage({ navigate }) {
  const [shop, setShop] = useState(null);

  useEffect(() => {
    let active = true;
    fetchOnlineMenu()
      .then((menu) => {
        if (active) setShop(menu?.shop || null);
      })
      .catch(() => {
        // The notice still reads fine without the shop's contact details.
      });
    return () => {
      active = false;
    };
  }, []);

  const shopName = shop?.name || "Hotdog ni Besh";
  const contactLines = [shop?.email, shop?.contact, shop?.address].filter(Boolean);

  return (
    <main className="online-shell">
      <header className="online-header">
        <button type="button" className="online-brand" onClick={() => navigate("/order")}>
          <img src={logoImg} alt="" className="online-brand-logo" />
          <span>{shopName}</span>
        </button>
      </header>
      <div className="online-body">
        <article className="oc-card oc-legal">
          <h1>Privacy Policy &amp; Cookies</h1>
          <p className="oc-muted">Last updated: {LAST_UPDATED}</p>

          <p>
            This notice explains what {shopName} collects when you order online, why, and what you can ask us to do
            with it. We follow the Philippine Data Privacy Act of 2012 (Republic Act No. 10173).
          </p>

          <h2>What we collect</h2>
          <ul>
            <li>Your name and email address, which you type at checkout.</li>
            <li>What you ordered, the total and the time of your order.</li>
            <li>The payment screenshot or screenshots you upload.</li>
          </ul>
          <p>
            We never ask for your GCash PIN, password or card number. We see only what is shown on the screenshot you
            send.
          </p>

          <h2>Why we use it</h2>
          <ul>
            <li>To prepare your order and check that your payment came through.</li>
            <li>To email you about your order: received, payment confirmed or not, ready for pickup, and thank you.</li>
            <li>To keep the shop's sales records.</li>
          </ul>
          <p>We do not sell your information or use it for advertising.</p>

          <h2>Who else handles it</h2>
          <p>We use a few services to run the ordering pages. They handle your information only for us:</p>
          <ul>
            <li>Vercel hosts the website.</li>
            <li>MongoDB Atlas stores orders and payment screenshots.</li>
            <li>Gmail (Google) sends the order emails.</li>
            <li>Google Fonts supplies the lettering, so your browser contacts Google, which sees your IP address.</li>
          </ul>

          <h2>How long we keep it</h2>
          <ul>
            <li>
              Payment screenshots are deleted automatically 30 days after the order is completed or cancelled, or 30
              days after it was placed if it was never finished.
            </li>
            <li>Order details (name, email, items, total) are kept as part of the shop's sales records.</li>
          </ul>

          <h2>How we protect it</h2>
          <p>
            The site uses a secure (HTTPS) connection. Your tracking link is a long random code that only you receive.
            Payment screenshots can be opened only by signed-in shop staff.
          </p>

          <h2>Your rights</h2>
          <p>
            You can ask to see the information we hold about you, have it corrected, or have it deleted or blocked. You
            can also object to how we use it. If you are not happy with our answer, you can complain to the National
            Privacy Commission (privacy.gov.ph).
          </p>

          <h2>Cookies and browser storage</h2>
          <ul>
            <li>
              <strong>Ordering:</strong> we set no cookies. Your cart and the details you type are saved in your
              browser's own storage, so they survive a refresh or a trip to your payment app. They are cleared once
              your order is placed. You can also clear them in your browser settings.
            </li>
            <li>
              <strong>Staff sign-in:</strong> shop staff get cookies that keep them signed in. These are needed for the
              system to work.
            </li>
            <li>We use no analytics, advertising or tracking cookies.</li>
            <li>
              To block abuse, your IP address is checked for a short time when you place an order. It is not saved
              with your order.
            </li>
          </ul>

          <h2>Contact us</h2>
          {contactLines.length > 0 ? (
            <p>
              For any privacy request or question, contact {shopName}:
              {contactLines.map((line) => (
                <span key={line} className="oc-legal-line">
                  {line}
                </span>
              ))}
            </p>
          ) : (
            <p>For any privacy request or question, please ask us at the shop.</p>
          )}

          <h2>Changes</h2>
          <p>If we change this notice, we will update the date at the top of this page.</p>

          <button type="button" className="online-btn online-btn--ghost oc-wide" onClick={() => navigate("/order")}>
            Back to ordering
          </button>
        </article>
      </div>
    </main>
  );
}
