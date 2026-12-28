// The largest amounts the inputs accept. The server holds the same numbers (costs.py; a test compares the two).
// They stop magnitude typos and sit above ordinary amounts in large-denomination currencies such as HUF (#113).
export const MAX_CHARGE_COST = 1000000; // a charge's manual total
