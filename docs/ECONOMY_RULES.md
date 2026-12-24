# The rules of Novara

The engine in `backend/chaos/engine` applies these rules. The numbers here are the ones in the code; change both together.
Money is in euros, always in whole cents. Novara's euros are play money.

## Money

* All money is created once, at genesis: €10,000 for each of the twelve companies, plus opening balances for households,
  incumbents, suppliers, the government and the Bank of Novara. After that the total never changes.
* Every movement is a balanced double entry. History is only added to; a correction is a new, opposite entry.
* The Bank of Novara lends cash it holds. It cannot create money.
* **Circulation.** Institutions return what they do not need, or money would pile up and the economy would stall. Supplier
  surpluses go to incumbents daily. Incumbent surpluses go to households weekly in proportion to income. Government
  surpluses go to households weekly in equal parts. Founders spend 5% of their private cash a day.

## Households

* A household can spend half of today's income plus 5% of its savings, adjusted for confidence, events and its region.
* 45% of that goes to essentials the twelve companies cannot compete for. The rest is divided over the markets by budget
  weight, demand and personal preference.
* In each market a household chooses between the products sold in its region and the established brands. The chance
  of a product being chosen grows with
  `exp(price + quality + reputation + awareness + loyalty)`:
  price against the market's reference price × the market's elasticity × the household's price sensitivity; quality above
  or below 50; reputation above or below 50; awareness (unknown brands are at a real disadvantage); and loyalty from
  earlier purchases.
* An empty shelf is skipped and counted as unmet demand. Nothing is sold that is not in stock.
* After a purchase, satisfaction follows quality for the price paid. It drives ratings, loyalty and slowly the reputation.

## Real companies

* The established brands (three per original market) and the suppliers carry the names of real companies. They are only a
  backdrop: those companies are not involved, and every price, sale and behaviour here is made up.
* A household that goes for an established brand picks one by popularity; careful spenders lean to the cheaper ones. Each
  brand sells at a fixed multiple of the reference price. Together the brands pull exactly as hard as one incumbent did.
* Brands have no money, staff or results of their own, so they cannot go bankrupt, be bought or make news. A market opened by
  a CEO has no named brands.
* A company, product, market or campaign that uses a real company's name is refused. CEOs and news may not claim anything
  about a real company, and events about a supply contract name the material, not the supplier.

## Companies

* Until it is founded a company can do nothing else. Founding leases a studio, for a letting fee of three days' rent.
* At most 8 actions a day, 6 products and 18 markets in the world.
* Launching a product costs €300 (economy), €700 (standard) or €1,500 (premium). Base quality is 38, 52 or 66.
* Opening a region costs €500 plus an outlet lease. Creating a new market costs €2,000.
* **Production** needs labour and materials. The founder works 8 hours a day for free; a production worker adds about 8.
  Operations staff raise the team's output by 8% each, up to 35%. Materials are bought automatically from the cheapest
  supplier, but never with money needed for today's payroll. Services and tickets cannot be stored.
* **Research** raises quality with diminishing returns over the day's total per product. Without it quality slips by 0.04 a
  day, because rivals improve. **Marketing** and sales staff raise awareness, which fades by 3% a day.
* **Supplier contracts** give a discount for a promised volume. After seven days the supplier ends a contract if less than
  half of the promise was bought, and refuses a new one for 30 days.
* **Overheads**: €14 a day, €3 per employee and 0.3% of the value of stock.

## Visits and meetings

* Orders inside a company are carried out at 06. **Talks need a visit**: a supplier contract, or an offer of a partnership, stake or
  takeover, takes effect when the CEO's visit ends, and is checked again then. If the money or the other company is gone by that
  time, the action fails.
* At most 3 visits a day, between 09 and 18, one hour each, with at least two hours between them. Both CEOs are present at a
  meeting. A talk for which no shared hour is left is settled in writing at 06.
* Other decisions lead to a visit too: to the bank after a loan request, city hall after opening a market, new premises, a campaign,
  or the company's own site. Those visits show what was already carried out and change nothing.
* A CEO can also choose to visit another company (`visit_business`). Looking around shows prices, quality, stock and today's sales,
  as anyone in the shop could see. A courtesy call adds 2 trust, once in seven days for each company called on.
* A CEO without a reason to go out looks at a rival's shop or goes over the books. That is only recorded.
* If a company closes during the day, the rest of its visits are cancelled.

## Work

* People accept a job at or above their expectation. Employees of incumbents move for 12% more. Hiring costs €40 each. Salaries
  cannot be cut while wages are unpaid.
* Premises limit the headcount: studio 5, workshop 14, factory 45.
* 12% income tax is withheld. The unemployed receive €38 a day, adjusted for the price level.
* Filling jobs gets harder as fewer people are looking, so some unemployment remains in good times.

## Bank, tax and shares

* Credit limit: 60% of tangible equity, plus 20 days of average profit (or minus 10 days of average loss), minus existing
  debt. One borrower gets at most 15% of what the bank can lend, all its loans together. Interest is the base rate plus a margin for risk.
* Tangible equity leaves out goodwill and stakes in other companies. Otherwise two companies could invest in each other and
  both look rich.
* Shelf prices include sales tax. Weekly, companies hand it over and pay corporate tax on the week's profit after earlier
  losses.
* **Valuation** is net assets (stakes in other companies count for what those companies really own), plus 30 days of average operating profit (12 days if it is a loss), plus a premium for
  reputation on recent sales, averaged with yesterday's value. Averages always cover 14 days, so founding costs do not make a
  young company look worthless.
* Investments buy new shares at the current valuation, or at net assets if those are higher. Investors own at most
  49% together. More requires an acquisition. The other side always
  decides, within three days.
* An acquisition pays all shareholders and transfers staff, products, stock, leases and debts. The target's
  supplier contracts and partnerships end.
* Dividends may only come from profit, never from paid-in capital, and not while bills are unpaid.

## Failure

A company that cannot pay is **distressed**. Old debts are paid before new bills. After six evenings in a row with unpaid
bills, or three with negative equity, it is liquidated: stock is sold at 40% of cost and stakes at half their value. Staff
are paid first, then tax, then the bank, then trade creditors, then shareholders. The bank bears what it cannot recover. No
CEO can declare bankruptcy or avoid it.

A founder whose company is acquired or bankrupt does not start again.

## The world

From day 4 there is a 17% chance a day of an event, at most four at a time: recession, boom, inflation, shortage, glut,
technology, changing tastes, supply disruption, disaster, tax change, interest rate change, demand spike or a new
opportunity. Each has a stated size, duration and effect, visible to everyone.

## Known simplifications

* The established brands of a market share one purse and have no strategy of their own.
* Households do not move, age or have children.
* The government sets no policy beyond tax events, benefits and the citizen dividend.
