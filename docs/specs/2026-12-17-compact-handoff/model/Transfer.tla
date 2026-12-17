----------------------------- MODULE Transfer -----------------------------
EXTENDS Naturals, FiniteSets
CONSTANTS Limit, Parts, Events, Faults, Omit
\* Each target has a fresh id, even after a withdrawal. 0 is the first main.
\* An unrelated sender has no lease. A broken gate lets it or a stale sender act.
Nobody == Limit + 2
Stranger == Limit + 3
Actors == (0..(Limit+1)) \cup {Stranger}
Guard(name) == Omit # name
VARIABLES owner, attempt, phase, lease, custody, receipts, interrupted,
          published, pending, applied, duplicate, issued
vars == <<owner, attempt, phase, lease, custody, receipts, interrupted,
          published, pending, applied, duplicate, issued>>
control == <<owner, attempt, phase, lease, custody, receipts, interrupted>>
work == <<published, pending, applied, duplicate>>
AllHeldBy(c) == \A p \in Parts : custody[p] = c
Proof(t) == {<<p,t>> : p \in Parts}
Matches == {r \in Proof(attempt) : custody[r[1]] = attempt}
Init == /\ owner = 0 /\ attempt = 0 /\ phase = "active" /\ lease = 0
        /\ custody = [p \in Parts |-> 0] /\ receipts = {} /\ interrupted = FALSE
        /\ published = {} /\ pending = {} /\ applied = {} /\ duplicate = [e \in Events |-> 0]
        /\ issued = <<0,0>>
\* A withdrawal may take effect only before replacement. A later stale abort is refused.
Prepare == /\ phase = "active" /\ attempt < Limit
           /\ phase' = "offered" /\ lease' = Nobody /\ attempt' = attempt + 1
           /\ receipts' = {} /\ UNCHANGED <<owner, custody, interrupted, work, issued>>
Withdraw == /\ Faults /\ (phase = "offered" \/ (~Guard("withdraw") /\ phase = "binding" /\ ~AllHeldBy(owner)))
            /\ phase' = "active" /\ lease' = owner /\ receipts' = {}
            /\ UNCHANGED <<owner, attempt, custody, interrupted, work, issued>>
Replace == /\ phase = "offered" /\ phase' = "binding"
           /\ pending' = IF Guard("inbox") THEN pending ELSE {}
           /\ UNCHANGED <<owner, attempt, lease, custody, receipts, interrupted, published, applied, duplicate, issued>>
Claim(p) == /\ phase = "binding" /\ custody[p] = owner
            /\ custody' = [custody EXCEPT ![p] = attempt]
            /\ UNCHANGED <<owner, attempt, phase, lease, receipts, interrupted, work, issued>>
\* A delayed acknowledgement can arrive before or after this part's new claim.
Acknowledge(p,t) == /\ phase = "binding" /\ t \in 1..attempt
                    /\ IF t = attempt THEN custody[p] = attempt ELSE Faults
                    /\ <<p,t>> \notin receipts
                    /\ receipts' = IF Guard("identity") /\ t # attempt THEN receipts ELSE receipts \cup {<<p,t>>}
                    /\ UNCHANGED <<owner, attempt, phase, lease, custody, interrupted, work, issued>>
Activate == /\ phase = "binding" /\ (receipts = Proof(attempt) \/ ~Guard("all"))
            /\ owner' = attempt /\ lease' = attempt /\ phase' = "active"
            /\ UNCHANGED <<attempt, custody, receipts, interrupted, work, issued>>
Interrupt == /\ Faults /\ ~interrupted /\ phase = "binding"
             /\ phase' = "recover" /\ interrupted' = TRUE /\ receipts' = {}
             /\ UNCHANGED <<owner, attempt, lease, custody, work, issued>>
Recover == /\ phase = "recover" /\ Guard("recovery") /\ phase' = "binding"
           /\ UNCHANGED <<owner, attempt, lease, custody, receipts, interrupted, work, issued>>
\* Check an attempted command against the lease, not against the invariant.
Allowed(c) == c = lease \/ ~Guard("fence")
Expected == IF phase = "active" THEN owner ELSE Nobody
Command(c) == /\ Faults /\ (c <= attempt \/ c = Stranger)
              /\ issued' = IF Allowed(c) THEN <<c,Expected>> ELSE <<Nobody,Nobody>>
              /\ UNCHANGED <<control, work>>
Publish(e) == /\ e \notin published /\ published' = published \cup {e}
              /\ pending' = pending \cup {e}
              /\ UNCHANGED <<control, applied, duplicate, issued>>
\* Durable inbox, stable event ids. Applying and recording an effect are atomic here.
Consume(e,c) == /\ e \in pending /\ c \in Actors /\ Allowed(c)
                /\ pending' = pending \ {e}
                /\ IF Guard("dedup") /\ e \in applied
                      THEN UNCHANGED <<applied, duplicate, issued>>
                      ELSE /\ applied' = applied \cup {e}
                           /\ duplicate' = [duplicate EXCEPT ![e] = IF @ = 2 THEN 2 ELSE @+1]
                           /\ issued' = <<c,Expected>>
                /\ UNCHANGED <<control, published>>
Redeliver(e) == /\ Faults /\ e \in applied /\ e \notin pending
                /\ pending' = pending \cup {e}
                /\ UNCHANGED <<control, published, applied, duplicate, issued>>
Finish == /\ phase = "active" /\ attempt = Limit /\ published = Events /\ pending = {}
          /\ UNCHANGED vars
Next == Prepare \/ Withdraw \/ Replace \/ Activate \/ Interrupt \/ Recover \/ Finish
        \/ (\E p \in Parts : Claim(p) \/ (\E t \in 1..attempt : Acknowledge(p,t)))
        \/ (\E c \in Actors : Command(c))
        \/ (\E e \in Events : Publish(e) \/ (\E c \in Actors : Consume(e,c)) \/ Redeliver(e))
OneController == /\ issued[1] = issued[2] /\ lease = Expected
ReceiptMatches == receipts \subseteq Matches
NoPartialControl == phase = "active" => AllHeldBy(owner) /\ (owner = attempt /\ owner # 0 => receipts = Proof(owner))
NoLoss == published = pending \cup applied
NoReplay == \A e \in Events : duplicate[e] <= 1
\* Exclude command retries and stale messages as witnesses of progress.
CanAdvance == \/ phase = "active" /\ (attempt = Limit \/ ENABLED Prepare)
              \/ ENABLED Replace \/ ENABLED Recover \/ ENABLED Activate
              \/ (\E p \in Parts : ENABLED Claim(p) \/ ENABLED Acknowledge(p,attempt))
=============================================================================
