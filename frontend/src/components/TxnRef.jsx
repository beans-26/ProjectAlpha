/** "TXN-20261130-6B1F2" -> the short code "6B1F2" large, the full id small and muted. */
export default function TxnRef({ reference }) {
  const short = (reference || "").split("-").pop();
  return (
    <span className="txn-ref">
      <strong className="txn-ref-short">{short}</strong>
      <span className="txn-ref-full">{reference}</span>
    </span>
  );
}
