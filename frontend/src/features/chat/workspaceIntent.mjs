const destinations={dashboard:'dashboard',research:'research','research lab':'research',compare:'compare','comparison':'compare','company comparison':'compare',valuation:'valuation',dcf:'valuation','dcf / valuation':'valuation',portfolio:'portfolio','portfolio & watchlist':'portfolio','investment board':'board','ask findoc':'assistant','chat':'assistant'};
export function workspaceIntent(query){
  const match=String(query).trim().match(/^(?:please\s+)?(?:open|go to|navigate to|switch to)\s+(?:the\s+)?(.+?)(?:\s+workspace)?[.!]?$/i);
  return match?destinations[match[1].toLowerCase()]||null:null;
}
