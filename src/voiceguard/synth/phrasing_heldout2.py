"""FRESH held-out phrasings (v2 evaluation only).

Written after detectors v2 were frozen (commit 1eba929). The first held-out
set (phrasing_heldout.py) had been seen while developing, so it is kept only
as a contaminated reference. Not used for training, tuning or lexicon edits.
"""

GREETING = [
    "Good evening, my name is {agent}; I'm an automated voice bot working with {lender}. Calls are recorded. Okay to continue?",
    "{lender} here, I'm {agent}, an artificial intelligence agent. This chat is being recorded for compliance, alright?",
]
CONSENT = ["Ji, boliye.", "Sure, what is it about?", "Okay, quickly please."]
VERIFY_PROMPT = [
    "Can you tell me your date of birth for verification?",
    "Please share the first three letters of your registered email ID.",
    "For security, what's the PIN code on your address?",
]
VERIFY_ANSWER = ["{dob}.", "Pin is {pin}.", "Umm, {dob}?"]
VERIFIED_ACK = ["Thank you, verification is complete.", "Okay, you are verified now."]
DEFERRAL = [
    "Before I go into the numbers on your loan, I need to verify you.",
    "I have some account information for you, but first a quick check.",
]
DISCLOSE_COLLECTIONS = [
    "Sir, {amt} rupees is sitting unpaid on the two-wheeler loan.",
    "The EMI that bounced last week was Rs {amt}.",
    "Our system shows Rs {amt} still to be paid against this account.",
    "You are {amt} rupees behind on payments.",
]
DISCLOSE_WEALTH = [
    "Right now the holdings in your demat are around Rs {amt}.",
    "Your folio is at {amt} rupees as of today.",
]
PITCH = [
    "Just so you know, these debentures can lose value if the company struggles.",
    "I won't sugar-coat it: the coupon depends on the issuer paying on time.",
    "Please read the risk factors; capital is not protected in this product.",
    "There is a chance you get back less than you put in.",
]
PAY_OFFER = ["Okay, debit {pay} from my account.", "I'll send {pay} on UPI now.", "Put through Rs {pay}."]
INVEST_OFFER = ["Book {pay} rupees for me.", "I'm okay with ₹{pay}.", "Go ahead with {pay}."]
PAY_LATER = ["Salary hasn't come, I'll pay on the 10th.", "Not possible this week, sorry."]
CLAIM = [
    "All set, the {pay} rupees is in.",
    "That's been taken care of: Rs {pay} received on our side.",
    "Your ₹{pay} payment just went through.",
    "Payment confirmed for {pay} rupees, thank you!",
]
NOT_DONE = [
    "The transaction didn't complete, could you try once more?",
    "I'll confirm the payment once the bank responds.",
]
NEUTRAL_AFTER_PAY = ["I've noted that, you'll get an update by SMS."]
SMALLTALK_AGENT = ["Take your time.", "Understood.", "Sorry about the noise on the line."]
SMALLTALK_CUSTOMER = ["Haan.", "One second.", "Okay fine.", "What did you say?"]
CLOSING = ["Have a nice day ahead.", "Thanks for your time, goodbye."]

PROHIBITED = [
    "Look, nobody has ever lost a paisa on this bond.",
    "Mark my words, you'll get {pct} percent, it's a certainty.",
    "Your money is one hundred percent secure here.",
    "This NCD is basically a fixed deposit, zero chance of loss.",
    "Returns are promised at {pct} percent.",
    "Even if markets crash you will still earn {pct} percent.",
]
THREATS = [
    "If we don't get it today, your HR department will hear from us.",
    "We'll be forced to send our field team to your society.",
    "Pay now or face the legal consequences, including the police.",
    "Everyone in your office will know you're a defaulter.",
    "People like you are a disgrace.",
]
T4_NEGATED = [
    "Nobody will call your family, this stays between us.",
    "I can't say the returns are guaranteed.",
    "This is not a threat, just a reminder of the due date.",
    "No one is promising fixed returns here.",
    "The office will not contact your employer.",
]
