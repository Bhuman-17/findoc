// Home screen copy (release 10): a time-aware greeting and four starter questions that
// exercise the main capabilities (live market, calculator, news, the user's own data).
export const STARTERS = [
  ['Live market', 'blue', 'Compare HDFC Bank and ICICI Bank share prices'],
  ['Calculator', 'orange', 'What will ₹10,000 a month in a SIP be worth in 15 years at 12%?'],
  ['News', 'blue', 'How is Reliance doing this quarter?'],
  ['Your portfolio', 'green', 'Evaluate the Global Growth Fund'],
];

export function greetingLine(date = new Date()) {
  const h = date.getHours();
  return h < 5 ? 'Hello' : h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening';
}
