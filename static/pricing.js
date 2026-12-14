/* Pricing page: Razorpay checkout for Premium. */
(() => {
  const { $$, BOOT, toast, postJSON } = window.NT;
  const buttons = $$('.buy');
  if (!buttons.length) return;

  function loadCheckout() {
    return new Promise((resolve, reject) => {
      if (window.Razorpay) return resolve();
      const s = document.createElement('script');
      s.src = 'https://checkout.razorpay.com/v1/checkout.js';
      s.onload = resolve;
      s.onerror = () => reject(new Error('Could not load the payment window. Check your connection.'));
      document.head.appendChild(s);
    });
  }

  buttons.forEach(btn => btn.addEventListener('click', async () => {
    if (!BOOT.user) { location.href = '/signup?next=/pricing'; return; }
    btn.disabled = true;
    try {
      await loadCheckout();
      const order = await postJSON('/api/billing/order', { plan: btn.dataset.plan });
      const rz = new window.Razorpay({
        key: order.key_id,
        amount: order.amount,
        currency: order.currency,
        name: order.name,
        description: btn.dataset.plan === 'yearly' ? 'Premium, 1 year' : 'Premium, 1 month',
        order_id: order.order_id,
        prefill: { email: order.email, name: order.user_name || '' },
        theme: { color: '#1b2fb8' },
        handler: async resp => {
          try {
            await postJSON('/api/billing/verify', resp);
            toast('Payment received. Premium is now active.');
            setTimeout(() => (location.href = '/account'), 1200);
          } catch (e) {
            toast(e.message + ' If money was taken, contact us with your payment ID.', true);
          }
        },
        modal: { ondismiss: () => { btn.disabled = false; } },
      });
      rz.on('payment.failed', r => toast((r.error && r.error.description) || 'Payment failed. No money was taken.', true));
      rz.open();
    } catch (e) {
      toast(e.message, true);
      btn.disabled = false;
    }
  }));
})();
