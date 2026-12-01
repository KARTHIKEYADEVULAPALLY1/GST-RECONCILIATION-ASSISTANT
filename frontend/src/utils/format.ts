/**
 * Utility functions for currency, date, and text formatting
 * Adhering to the GST Reconciliation Assistant design guidelines:
 * - All monetary values displayed with ₹ prefix and 2 decimal places
 * - Human-readable IDs rather than raw UUIDs
 */

export function formatCurrency(amount: string | number | null | undefined): string {
  if (amount === null || amount === undefined || amount === '') {
    return '₹0.00';
  }
  const numericVal = typeof amount === 'number' ? amount : parseFloat(amount);
  if (isNaN(numericVal)) {
    return '₹0.00';
  }

  // Format with 2 decimal places and Indian numbering grouping or standard locale
  const formatted = Math.abs(numericVal).toLocaleString('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });

  return numericVal < 0 ? `-₹${formatted}` : `₹${formatted}`;
}

export function formatNumber(val: number | null | undefined): string {
  if (val === null || val === undefined) return '0';
  return val.toLocaleString('en-IN');
}

export function formatPercent(rate: number | null | undefined): string {
  if (rate === null || rate === undefined || isNaN(rate)) return '0.0%';
  return `${rate.toFixed(1)}%`;
}

export function formatDate(dateStr: string | null | undefined): string {
  if (!dateStr) return '—';
  try {
    const d = new Date(dateStr);
    if (isNaN(d.getTime())) return dateStr;
    return d.toLocaleDateString('en-IN', {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
    });
  } catch {
    return dateStr;
  }
}

export function formatDateTime(dateStr: string | null | undefined): string {
  if (!dateStr) return '—';
  try {
    const d = new Date(dateStr);
    if (isNaN(d.getTime())) return dateStr;
    return d.toLocaleString('en-IN', {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false,
    });
  } catch {
    return dateStr;
  }
}

export function formatMonthName(month: number): string {
  const months = [
    'January', 'February', 'March', 'April', 'May', 'June',
    'July', 'August', 'September', 'October', 'November', 'December'
  ];
  return months[month - 1] || `Month ${month}`;
}

/**
 * Transforms raw UUIDs to clean human-readable identifiers
 * e.g. "a1b2c3d4-e5f6-..." -> "REC-A1B2C3"
 */
export function formatId(uuid: string | null | undefined, prefix = 'REC'): string {
  if (!uuid) return '—';
  const clean = uuid.replace(/-/g, '').toUpperCase();
  return `${prefix}-${clean.slice(0, 6)}`;
}
