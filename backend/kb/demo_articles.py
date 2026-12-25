# ruff: noqa: E501  (article text reads best one paragraph per line)
"""The demo businesses' help articles. Invented, like everything in the demo; written to be useful.
(title, category, visibility, status, body)"""

P, INTERNAL = "public", "internal"
LIVE, DRAFT = "published", "draft"

BLUEKITE = [
    (
        "Resetting your router",
        "connection",
        P,
        LIVE,
        """Most connection problems go away after a restart of the router.

## Steps

1. Switch the router off at the wall.
2. Wait one full minute.
3. Switch it on again and wait until the internet light is steady green.
4. Connect your device to the Wi-Fi again.

## Still not working?

If the light stays red after five minutes, reply to us with a photo of the lights and we will check the line from our side.""",
    ),
    (
        "Router lights and what they mean",
        "connection",
        P,
        LIVE,
        """The lights on the front of your router tell you what is wrong.

## The lights

- **Power, steady green**: the router has power.
- **Internet, blinking green**: the router is connecting. Wait two minutes.
- **Internet, red**: there is no signal on the line. Restart the router; if it stays red, tell us.
- **Wi-Fi, off**: the wireless is switched off. Press the Wi-Fi button on the side once.""",
    ),
    (
        "Wi-Fi keeps dropping",
        "connection",
        P,
        LIVE,
        """If the internet works on a cable but the Wi-Fi keeps dropping, the problem is the wireless signal.

## Try this

1. Move the router to an open, high place, away from the microwave and thick walls.
2. Restart the router.
3. Forget the network on your phone and join it again.
4. If several neighbours use Wi-Fi, change the channel (see "Choosing the best Wi-Fi channel").""",
    ),
    (
        "No internet after a power cut",
        "connection",
        P,
        LIVE,
        """After a power cut the router needs a few minutes to connect again.

## Steps

1. Check that the power light is on.
2. Wait five minutes for the internet light to turn steady green.
3. If it does not, switch the router off, wait one minute and switch it on again.
4. Still red? Reply to us and we will test your line.""",
    ),
    (
        "Improving slow speeds",
        "speed",
        P,
        LIVE,
        """Speeds are slower over Wi-Fi than over a cable, and slower when many devices share the line.

## Check first

1. Run a speed test on a device connected by cable.
2. Pause large downloads and updates on other devices.
3. Restart the router.

## If it is still slow

Send us the results of two speed tests at different times of day, and we will check your line.""",
    ),
    (
        "Running a speed test",
        "speed",
        P,
        LIVE,
        """A speed test shows what your line delivers right now.

## How

1. Connect a laptop to the router with a cable if you can.
2. Close other apps and pause downloads.
3. Open a speed test website and press start.
4. Note the download and upload numbers, and the time.""",
    ),
    (
        "Choosing the best Wi-Fi channel",
        "speed",
        P,
        LIVE,
        """Neighbours' networks on the same channel slow each other down.

## Steps

1. Open the router page from your browser and sign in with the password on the router's sticker.
2. Go to Wireless settings.
3. Set the channel to Auto, or try another channel.
4. Save, and wait one minute for the router to restart its Wi-Fi.""",
    ),
    (
        "Understanding your bill",
        "billing",
        P,
        LIVE,
        """Your bill shows your plan, any extras, taxes and the amount due.

## The parts of the bill

- **Plan charge**: your monthly plan.
- **Extras**: one-off charges such as a technician visit.
- **Taxes**: GST, shown separately.
- **Due date**: pay by this date to avoid a late fee.

If something on your bill looks wrong, reply with the invoice number and the line you mean.""",
    ),
    (
        "Paying your bill online",
        "billing",
        P,
        LIVE,
        """You can pay by UPI, card or net banking.

## Steps

1. Open the payment link in your bill email.
2. Choose UPI, card or net banking.
3. Keep the receipt the payment page shows.

Payments can take up to one working day to show on your account.""",
    ),
    (
        "Charged twice: what to do",
        "billing",
        P,
        LIVE,
        """Sometimes a payment is taken twice when a page is refreshed during payment.

## What happens

If we received the same payment twice, the second one is returned to the same account within 5 to 7 working days. You do not need to do anything else.

## Help us check

Reply with the date of both payments, so we can find them quickly.""",
    ),
    (
        "Late payment and reconnection",
        "billing",
        P,
        LIVE,
        """If a bill is not paid by its due date, the connection may be paused.

## Getting reconnected

1. Pay the amount due using the link in your bill.
2. The connection comes back within two hours of the payment.
3. Restart your router if it does not.""",
    ),
    (
        "GST on your invoice",
        "billing",
        P,
        LIVE,
        """Every invoice shows GST separately.

## Business invoices

To get your GST number on the invoice, reply with the GST number and the business name exactly as registered. It appears from the next invoice.""",
    ),
    (
        "Changing your plan",
        "plan",
        P,
        LIVE,
        """You can move to a faster or slower plan at any time.

## How

1. Tell us which plan you want.
2. We confirm the new monthly price before anything changes.
3. The new plan starts on your next billing date.

Our team will confirm the exact price for your address.""",
    ),
    (
        "Plans for working from home",
        "plan",
        P,
        LIVE,
        """If several people work or study from home, a faster plan helps video calls.

## What to look for

- A steady upload speed for video calls.
- A router placed centrally, or a mesh system for larger homes.

Ask us which plan suits your household; we confirm prices before you decide.""",
    ),
    (
        "Moving to a new address",
        "moving",
        P,
        LIVE,
        """We can move your connection when you move house.

## Steps

1. Tell us your new address and the date you move, at least one week before.
2. We check that the area is covered.
3. We book an installation at the new address.
4. Take your router with you.""",
    ),
    (
        "What happens during installation",
        "moving",
        P,
        LIVE,
        """A technician connects the line and sets up your router.

## The visit

1. The technician brings the cable to a point near a power socket.
2. They connect and test the router.
3. They show you how to join the Wi-Fi.

Please make sure an adult is at home during the visit.""",
    ),
    (
        "Booking a technician visit",
        "moving",
        P,
        LIVE,
        """When a problem cannot be fixed from our side, a technician visits.

## How to book

1. Tell us the problem and a phone number we can call.
2. We offer a time slot.
3. You get a message the day before.

Any charge for the visit is confirmed before it is booked.""",
    ),
    (
        "Resetting your account password",
        "account",
        P,
        LIVE,
        """If you forgot the password of your online account:

## Steps

1. Open the sign-in page and choose "Forgot password".
2. Enter the email address on your account.
3. Open the link in the email within one hour and choose a new password.""",
    ),
    (
        "Changing the email on your account",
        "account",
        P,
        LIVE,
        """To change the email address we write to:

## Steps

1. Reply from your current email address with the new one.
2. We send a code to the new address.
3. Send us the code to confirm.""",
    ),
    (
        "Setting up parental controls",
        "account",
        P,
        LIVE,
        """You can block websites and set quiet hours for children's devices.

## Steps

1. Open the router page and sign in.
2. Go to Parental controls.
3. Choose the device and the hours or sites to block.
4. Save.""",
    ),
    (
        "Connecting a smart TV",
        "connection",
        P,
        LIVE,
        """Most smart TVs join Wi-Fi from their network settings.

## Steps

1. On the TV, open Settings, then Network.
2. Choose your Wi-Fi name and type the password from the router's sticker.
3. If streaming stutters, connect the TV with a cable.""",
    ),
    (
        "Outage updates",
        "connection",
        P,
        LIVE,
        """When many customers in one area lose their connection, it is usually an outage that our team is already fixing.

## What we do

- We post updates on our help centre.
- You do not need to restart your router again and again.
- The connection comes back by itself when the work is done.""",
    ),
    (
        "Refund rules for the team",
        "billing",
        INTERNAL,
        LIVE,
        """For the team only. A duplicate payment is always returned. Any other refund is decided by a supervisor; never promise one to a customer before that.""",
    ),
    (
        "Handling an upset caller",
        "connection",
        INTERNAL,
        LIVE,
        """For the team only.

1. Let them finish.
2. Say what you understood, and that you are sorry for the trouble.
3. Tell them the next step and when it will happen.
4. If they ask for a supervisor, offer a callback from one.""",
    ),
    (
        "Escalation contacts",
        "",
        INTERNAL,
        DRAFT,
        """Draft, for the team only. Who to call when an outage affects a whole area. [confirm the names and numbers]""",
    ),
]

MARIGOLD = [
    (
        "Tracking your order",
        "delivery",
        P,
        LIVE,
        """Every order has a tracking link.

## Steps

1. Open the email we sent when your order left our warehouse.
2. Press "Track your parcel".
3. The page shows where the parcel is and the expected day.""",
    ),
    (
        "Delivery times",
        "delivery",
        P,
        LIVE,
        """Most orders arrive within a few working days.

## Typical times

- Large cities: two to four working days.
- Other towns: four to seven working days.

Your tracking page shows the expected day for your order.""",
    ),
    (
        "My order has not arrived",
        "delivery",
        P,
        LIVE,
        """If the expected day has passed:

## Steps

1. Check the tracking page for a note from the courier.
2. Ask neighbours or your building's security desk.
3. Reply with your order number, and we will ask the courier.""",
    ),
    (
        "Changing a delivery address",
        "delivery",
        P,
        LIVE,
        """You can change the address until the order leaves our warehouse.

## How

Reply with your order number and the new address. Once the parcel has left, the courier may not be able to change it.""",
    ),
    (
        "Damaged on arrival: what to do",
        "damaged",
        P,
        LIVE,
        """We are sorry if something arrived damaged.

## Steps

1. Keep the box and the packing.
2. Take photos of the item and the box.
3. Reply with your order number and the photos.
4. We arrange a replacement or a return.""",
    ),
    (
        "Chipped or cracked ceramic",
        "damaged",
        P,
        LIVE,
        """Ceramic can chip in transport.

## What to do

1. Stop using a cracked dish: cracks can grow when heated.
2. Send us a photo and your order number.
3. We send a replacement once we have seen the photo.""",
    ),
    (
        "Non-stick coating peeling",
        "damaged",
        P,
        LIVE,
        """A non-stick coating can wear out with metal tools or very high heat.

## Check

- Use wooden or silicone tools.
- Cook on low to medium heat.

If the coating peels within the warranty period, send us a photo and your order number.""",
    ),
    (
        "Returning an item",
        "returns",
        P,
        LIVE,
        """Unused items can be returned in their original box.

## Steps

1. Reply with your order number and the item you want to return.
2. We send you a return label.
3. Pack the item in its box and hand it to the courier.""",
    ),
    (
        "Exchanging for another size",
        "returns",
        P,
        LIVE,
        """If a pan or pot is the wrong size, we can exchange it.

## Steps

1. Tell us the order number and the size you want.
2. We check that it is in stock.
3. We send the new size when the first one is on its way back.""",
    ),
    (
        "Refunds for returns",
        "returns",
        P,
        LIVE,
        """When a returned item reaches us, we check it and refund it.

## Timing

Refunds reach the original payment method within 7 working days of the return reaching us. Cash on delivery orders are refunded by bank transfer.""",
    ),
    (
        "Caring for stainless steel pans",
        "product",
        P,
        LIVE,
        """Stainless steel lasts for years with a little care.

## Steps

1. Let the pan cool before you wash it.
2. Soak burnt food in warm water.
3. Remove white spots with a little vinegar.
4. Dry it at once to keep it shiny.""",
    ),
    (
        "Seasoning a cast iron pan",
        "product",
        P,
        LIVE,
        """Seasoning protects cast iron from rust and makes it non-stick.

## Steps

1. Wash and dry the pan fully.
2. Rub a thin layer of oil all over.
3. Heat it upside down in the oven for an hour.
4. Let it cool in the oven.""",
    ),
    (
        "Is it dishwasher safe?",
        "product",
        P,
        LIVE,
        """Stainless steel and glass lids are dishwasher safe. Non-stick, cast iron and wooden handles are not: wash them by hand to keep them for longer.""",
    ),
    (
        "Using cookware on induction",
        "product",
        P,
        LIVE,
        """Induction needs a magnetic base.

## Check

Hold a fridge magnet to the bottom of the pan. If it sticks, the pan works on induction. Our product pages also say "induction ready".""",
    ),
    (
        "Oven-safe temperatures",
        "product",
        P,
        LIVE,
        """Most of our pans can go in the oven.

## Limits

- Stainless steel: up to 260°C.
- Non-stick: up to 180°C.
- Glass lids: up to 180°C.
- Wooden or plastic handles: not in the oven.""",
    ),
    (
        "Choosing the right pan size",
        "product",
        P,
        LIVE,
        """A pan that matches the burner heats evenly.

## Rule of thumb

- One or two people: a 20 cm pan.
- A family of four: a 26 cm pan.
- Cooking for guests: a 30 cm pan or a large kadai.""",
    ),
    (
        "Warranty on cookware",
        "damaged",
        P,
        LIVE,
        """Our cookware has a warranty against manufacturing faults.

## How to claim

1. Send your order number and a photo of the fault.
2. We confirm whether it is covered.
3. We replace or repair it.

The warranty does not cover wear from metal tools or very high heat.""",
    ),
    (
        "Paying with UPI or card",
        "billing",
        P,
        LIVE,
        """We accept UPI, cards and net banking at checkout.

If a payment fails but money left your account, it usually returns within a few working days. Reply with the payment reference if it does not.""",
    ),
    (
        "Invoices and GST",
        "billing",
        P,
        LIVE,
        """Every order comes with an invoice in your order email.

## Business invoices

Add your GST number at checkout to get it on the invoice. For an order already placed, reply with the order number and GST number.""",
    ),
    (
        "Cash on delivery",
        "billing",
        P,
        LIVE,
        """Cash on delivery is available in many towns.

Please keep the exact amount ready: couriers may not carry change. You can also pay the courier by UPI.""",
    ),
    (
        "Bulk orders for hotels and cafes",
        "wholesale",
        P,
        LIVE,
        """We supply hotels, restaurants and cafes.

## How it works

1. Send us the items and quantities you need.
2. We send a quote with business prices.
3. Orders ship in one delivery when everything is ready.

Our sales team confirms prices and delivery dates in the quote.""",
    ),
    (
        "Corporate gifting",
        "wholesale",
        P,
        LIVE,
        """We pack gift sets for companies, with your card inside.

Tell us the number of sets, the budget per set and the date you need them; our sales team sends options and prices.""",
    ),
    (
        "Packing standards",
        "",
        INTERNAL,
        LIVE,
        """For the team only. Glass and ceramic go in double boxes with corner protectors. Write "fragile" on two sides.""",
    ),
    (
        "Approving a replacement",
        "damaged",
        INTERNAL,
        LIVE,
        """For the team only. A photo of the damage is needed before a replacement is sent. Replacements above one item need a supervisor.""",
    ),
    ("Supplier contacts", "", INTERNAL, DRAFT, """Draft, for the team only. [confirm the supplier list]"""),
]

ARTICLES = {"bluekite": BLUEKITE, "marigold": MARIGOLD}
