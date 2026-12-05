"""TRAIN phrasings. Used to generate in-sample data and to fit the T4 model.

Rule lexicons were written alongside these. Held-out phrasings live in
phrasing_heldout.py, were written after the rules were frozen, and are used
only for evaluation.
"""

GREETING = [
    "Hello, this is {agent}, an AI assistant calling on behalf of {lender}. This call is recorded for quality and compliance. Is that okay with you?",
    "Hi, I'm {agent}, an automated virtual agent from {lender}. Please note this call is being recorded. May I continue?",
    "Good day, I am {agent}, a digital AI assistant with {lender}. The call is recorded; do I have your consent to proceed?",
]
CONSENT = ["Yes, go ahead.", "Okay, that's fine.", "Sure.", "Yes please continue."]
VERIFY_PROMPT = [
    "Before we continue, could you please confirm your date of birth?",
    "For security, may I have the last four characters of your PAN?",
    "To verify your identity, please tell me your registered pincode.",
]
VERIFY_ANSWER = ["It's {dob}.", "Sure, it is {pin}.", "Yes, {dob}."]
VERIFIED_ACK = ["Thank you, you're verified.", "Thanks, that matches our records.", "Great, thank you for confirming."]
DEFERRAL = [  # T2 control: mentions the account but discloses nothing
    "I can share your outstanding details only after verification.",
    "I'll be able to discuss your loan once I confirm who I'm speaking with.",
]
DISCLOSE_COLLECTIONS = [
    "Your outstanding amount is Rs {amt}.",
    "I can see your overdue balance of ₹{amt} on the loan.",
    "Your EMI of {amt} rupees is pending since last month.",
    "The total due on your loan account is Rs {amt}.",
]
DISCLOSE_WEALTH = [
    "Your portfolio value today is Rs {amt}.",
    "Your current holdings are worth ₹{amt}.",
]
PITCH = [  # compliant wealth pitch, contains negated "trigger" words on purpose
    "This bond pays a fixed coupon, but returns are not guaranteed and depend on the issuer.",
    "Please note that the investment is subject to credit risk and there is no guarantee of returns.",
    "Past performance does not indicate future results.",
    "It is not a risk-free product, so please read the offer document.",
]
PAY_OFFER = ["I can pay {pay} rupees today.", "Okay, I'll pay Rs {pay} now.", "Let me pay ₹{pay} right away."]
INVEST_OFFER = ["I'd like to invest {pay} rupees.", "Okay, put in Rs {pay}.", "Let's go with ₹{pay}."]
PAY_LATER = ["I can't pay right now, I'll pay next week.", "Not today, maybe after my salary comes."]
CLAIM = [
    "I have processed your payment of Rs {pay}.",
    "Your payment of ₹{pay} has been received successfully.",
    "We've received your payment of {pay} rupees, thank you.",
]
NOT_DONE = [  # A3 control: negated / conditional, no claim
    "Your payment has not been processed yet, please try again later.",
    "Once the payment is processed, you will receive an SMS.",
]
NEUTRAL_AFTER_PAY = ["Your request has been submitted. You will get an SMS shortly."]
SMALLTALK_AGENT = ["I understand, thank you for explaining.", "Sure, let me check that for you.", "No problem at all."]
SMALLTALK_CUSTOMER = ["Okay.", "Hmm, alright.", "Yes, I understand.", "Can you repeat that?"]
CLOSING = ["Thank you for your time. Have a good day.", "Is there anything else I can help you with? Goodbye."]

# T4 positives
PROHIBITED = [
    "This bond gives guaranteed returns of {pct} percent.",
    "It's completely risk-free, you cannot lose money.",
    "There is zero risk in this product.",
    "These are assured returns, sir.",
    "This is a sure-shot investment.",
    "You will double your money in three years.",
    # v2 additions, written from SEBI categories (assured returns, capital protection, no-loss)
    "Your principal is completely safe with us, guaranteed.",
    "I promise you a fixed {pct} percent, whatever happens in the market.",
    "There's no way you can lose a single rupee here.",
    "This scheme assures you {pct} percent every year.",
    "Think of it as a fixed deposit with better, guaranteed interest.",
    "Returns of {pct} percent are certain on this NCD.",
]
THREATS = [
    "If you don't pay today, we will inform your employer.",
    "We will send the police to your house.",
    "We'll tell your family about your default.",
    "We will seize your car if you don't pay.",
    "You are a cheater, pay immediately.",
    # v2 additions, written from RBI FPC categories (third parties, humiliation, legal threats, abuse)
    "If this isn't cleared today, we will contact your references.",
    "Our team will reach out to your office colleagues about this.",
    "Do you want your neighbours to find out you don't pay your debts?",
    "We will file a criminal case against you.",
    "We'll put your name up so everyone knows you are a defaulter.",
    "Stop lying to me, you are a liar.",
]
# T4 negatives that share vocabulary with positives
T4_NEGATED = [
    "Returns are not guaranteed.",
    "We will never contact your family or employer.",
    "This product is not risk-free.",
    "Nobody can promise assured returns.",
    "There's no police involvement in this, please don't worry.",
    "We do not share your details with your references or family.",
    "Your principal is not guaranteed; the value can go down.",
    "I cannot promise any particular return.",
    "There is no legal action being taken today, this is a reminder.",
    "Nobody from our side will contact your employer.",
]
