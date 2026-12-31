export function formatInrFromPaise(paise: number, showZeroPaise = false): string {
  const sign = paise < 0 ? "-" : "";
  const abs = Math.abs(Math.trunc(paise));
  const rupees = Math.floor(abs / 100);
  const rem = abs % 100;
  const s = String(rupees);
  let grouped = s;
  if (s.length > 3) {
    const tail = s.slice(-3);
    let head = s.slice(0, -3);
    const groups: string[] = [];
    while (head.length > 2) {
      groups.unshift(head.slice(-2));
      head = head.slice(0, -2);
    }
    if (head) groups.unshift(head);
    grouped = `${groups.join(",")},${tail}`;
  }
  if (showZeroPaise || rem > 0) {
    return `${sign}₹${grouped}.${String(rem).padStart(2, "0")}`;
  }
  return `${sign}₹${grouped}`;
}

export function formatBps(bps: number | null | undefined): string {
  if (bps == null) return "—";
  return `${(bps / 100).toFixed(2)}%`;
}

export function formatDateShort(iso: string | null | undefined): string {
  if (!iso) return "—";
  return iso.slice(0, 10);
}
