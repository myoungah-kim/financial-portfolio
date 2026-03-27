/*
 ACCOUNT_LIST
 */
with accounts as (
    SELECT
        ts
        , brokerage
        -- , resAccount
        , resAccountName || ' ' || resAccountNickName                                               AS AccountName
        , resAccountDisplay                                                                         as Account
        , resValuationAmt + coalesce(nullif(resWithdrawalAmt,''), nullif(resDepositReceived,''))    as total
        , coalesce(nullif(resWithdrawalAmt,''), nullif(resDepositReceived,''))                      as Deposit    -- 출금가능금액/예수금
        , resValuationAmt                                                                           as ValuationAmt   -- 매입 평가금액
        , coalesce(nullif(resPrincipal,''), nullif(resPurchaseAmount,''))                           as PurchaseAmount   -- 원금 / 매입금액
        , row_number() over (partition by brokerage, resAccountDisplay order by ts desc) as rnk
   from account_list
   )
select
    ts
    ,brokerage
    ,AccountName
    ,Account
    ,total
    ,Deposit    -- 출금가능금액/예수금
    ,round(Deposit*1.000/nullif(total,0), 4) as deposit_ratio
    ,ValuationAmt   -- 매입 평가금액
    ,PurchaseAmount   -- 원금 / 매입금액
from accounts
where rnk = 1
;

/*
 BALANCE_ITEMS
 */

with balances as (
    select
        *
        , row_number() over (partition by brokerage, account_no, resItemName order by ts desc) as rnk
    from balance_items
)
select
    ts
    , brokerage
    , account_no
    , resProductType
    , resItemName
    , resItemCode
    , resPresentAmt -- 현재가
    , sum(resQuantity) as Quantity
    , sum
from balances
where rnk = 1
;


매입금액	resPurchaseAmount
평가금액	resValuationAmt
평가손익	resValuationPL
수익률	resEarningsRate
통화코드	resAccountCurrency
