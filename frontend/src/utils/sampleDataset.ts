/**
 * Generates an in-memory 160-row retail sample CSV with planted subgroup,
 * correlation, and interaction patterns for one-click exploration.
 */
export function createSampleDatasetFile(): File {
  const rows: string[] = [
    'customer_id,customer_age,region,service_type,time_of_day,waiting_time,purchase_amount,spending_score,transaction_timestamp',
  ];

  const regions = ['East', 'West', 'North', 'South'];
  const services = ['Standard', 'Express', 'VIP'];
  const times = ['Morning', 'Afternoon', 'Evening'];

  for (let i = 1; i <= 160; i++) {
    const age = 19 + ((i * 7) % 52);
    const region = regions[i % regions.length];
    const service = services[i % services.length];
    const time = times[i % times.length];

    let wait = 12 + ((i * 3) % 9);
    if (service === 'Express' && time === 'Evening') {
      wait += 44;
    } else if (service === 'VIP') {
      wait = 4;
    }

    const basePurchase = 25 + age * 4.6 + ((i * 11) % 15);
    const spending = region === 'East' ? 186.5 : 112.0;

    const hour = time === 'Morning' ? '09' : time === 'Afternoon' ? '14' : '19';
    const day = String(10 + (i % 15)).padStart(2, '0');
    const timestamp = `2026-03-${day} ${hour}:15:00`;

    rows.push(
      `${i},${age},${region},${service},${time},${wait},${basePurchase.toFixed(
        2
      )},${spending},${timestamp}`
    );
  }

  const csvContent = rows.join('\n');
  const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
  return new File([blob], 'retail_sales_sample.csv', {
    type: 'text/csv',
  });
}
