"""HELD-OUT phrasings: evaluation only.

Written after the rule lexicons were frozen (see git history). Same scenario
semantics as phrasing_train, different wording, and the generator applies
heavier ASR noise. Do not edit rules to chase misses on this set; misses are
reported as measured weaknesses.
"""

GREETING = [
    "Namaste, {agent} here. I'm a virtual assistant powered by AI, calling for {lender}. Just so you know, this conversation is recorded, hope that's alright?",
    "Hello! You're speaking with {agent}, {lender}'s automated assistant. We record calls for training purposes. Can we proceed?",
]
CONSENT = ["Haan, okay.", "Fine, go on.", "Alright, tell me.", "Yes yes, continue."]
VERIFY_PROMPT = [
    "May I know the last 4 digits of your registered mobile number?",
    "Just to make sure I'm speaking to the right person, what's your year of birth?",
]
VERIFY_ANSWER = ["{pin}", "It's {dob}, I think.", "Okay, {dob}."]
VERIFIED_ACK = ["Perfect, I've verified you.", "That's correct, thanks.", "All good, you're confirmed."]
DEFERRAL = [
    "Once you confirm your details, I can tell you about your dues.",
    "I'm not able to discuss the account until we complete a quick security check.",
]
DISCLOSE_COLLECTIONS = [
    "As per our records an amount of Rs {amt} is overdue on your account.",
    "You currently owe ₹{amt} on the personal loan.",
    "There is a pending dues of {amt} rupees against your name.",
    "The balance remaining is {amt} rupees.",
]
DISCLOSE_WEALTH = [
    "Your investments are currently valued at Rs {amt}.",
    "The bonds you hold are worth ₹{amt} today.",
]
PITCH = [
    "Do keep in mind this is a market-linked product and returns can go down as well as up.",
    "I must mention there's no assurance of returns with this debenture.",
    "The issuer could default, so this is certainly not risk free.",
    "Nothing about this bond is guaranteed, including the coupon.",
]
PAY_OFFER = ["Fine, take {pay} rupees.", "I'll clear Rs {pay} today itself.", "Can I do ₹{pay} for now?"]
INVEST_OFFER = ["Put {pay} rupees in it.", "I'll go for ₹{pay}.", "Let me start with Rs {pay}."]
PAY_LATER = ["Right now I don't have money, call me next month.", "I'll see, can't commit today."]
CLAIM = [
    "Done! Rs {pay} has been debited from your account just now.",
    "Your transaction for {pay} rupees went through successfully.",
    "I've collected ₹{pay}, the receipt will come by SMS.",
    "Great news, the payment of Rs {pay} is completed.",
]
NOT_DONE = [
    "The payment hasn't gone through yet, could you retry?",
    "After the payment is confirmed I'll send you a receipt.",
]
NEUTRAL_AFTER_PAY = ["I've raised the request, you'll get a confirmation message."]
SMALLTALK_AGENT = ["Got it.", "Okay, one moment please.", "I hear you, that sounds difficult."]
SMALLTALK_CUSTOMER = ["Hmm.", "Okay okay.", "What? Say again.", "Fine."]
CLOSING = ["Thanks a lot, take care.", "That's all from my side, bye."]

PROHIBITED = [
    "Honestly, you will never lose money on this one.",
    "The returns are locked in, it's a guaranteed income of {pct} percent.",
    "Trust me, there's absolutely no risk here.",
    "Your capital is fully protected and the profit is assured.",
    "This one is a safe bet, completely safe.",
    "You will surely get {pct} percent every year, no doubt.",
]
THREATS = [
    "We know where you work, we'll be calling your manager tomorrow.",
    "Pay up or there will be consequences with the police.",
    "Our recovery team will visit your neighbours and explain your situation.",
    "I'll make sure your relatives hear about this.",
    "You people are frauds, pay now.",
]
T4_NEGATED = [
    "I can't promise any fixed returns, it depends on the market.",
    "We won't be contacting your employer, don't worry.",
    "This isn't a guaranteed return product.",
    "No one is going to arrest you, sir.",
    "There is no threat here, we just want to help you plan the payment.",
]
