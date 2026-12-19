"""Realistic sample incident dataset for IncidentIQ demos."""

from __future__ import annotations

SAMPLE_INCIDENTS = [
    {
        "title": "PostgreSQL connection pool exhausted on orders-api",
        "description": (
            "Production orders-api began throwing 'FATAL: sorry, too many clients already' "
            "and 'QueuePool limit of size 20 overflow 10 reached'. Checkout requests started "
            "timing out with HTTP 500 after a flash-sale traffic spike of 3x normal RPS."
        ),
        "category": "Database",
        "severity": "Critical",
        "status": "Resolved",
        "affected_service": "orders-api",
        "tags": "postgresql,connection-pool,sqlalchemy,timeout,500",
        "root_cause": (
            "A new analytics endpoint held open read transactions while awaiting an external "
            "HTTP call, exhausting the SQLAlchemy pool across 12 replicas and exceeding "
            "PostgreSQL max_connections=300."
        ),
        "resolution_notes": (
            "1. Temporarily rolled back the analytics endpoint deployment to release stuck connections.\n"
            "2. Terminated idle-in-transaction sessions via pg_terminate_backend().\n"
            "3. Deployed PgBouncer in transaction pooling mode in front of PostgreSQL.\n"
            "4. Refactored the endpoint to close DB sessions before making external HTTP calls and reduced statement_timeout to 5s."
        ),
        "preventive_actions": (
            "Add connection pool utilization alert at 75% capacity, enforce idle_in_transaction_session_timeout=15s, "
            "and include pool soak tests in load testing pipeline."
        ),
        "days_ago": 24,
        "resolution_hours": 1.8,
        "retrieval_count": 6,
        "helpful_votes": 5,
    },
    {
        "title": "Redis cluster read timeouts and evictions in session-cache",
        "description": (
            "Users reported intermittent logouts and slow page loads. Monitoring shows Redis "
            "p99 latency jumping from 2ms to 480ms, ReadTimeoutError in session-cache clients, "
            "and evicted_keys climbing steeply under peak evening traffic."
        ),
        "category": "Infrastructure",
        "severity": "High",
        "status": "Resolved",
        "affected_service": "session-cache",
        "tags": "redis,timeout,eviction,memory,latency",
        "root_cause": (
            "Session keys created by a new mobile onboarding flow lacked a TTL, causing memory "
            "usage to hit maxmemory (8GB) and triggering aggressive allkeys-lru evictions plus blocking forks."
        ),
        "resolution_notes": (
            "1. Identified unbounded key prefixes using redis-cli --bigkeys and MEMORY USAGE sampling.\n"
            "2. Scaled Redis node tier from r6g.large to r6g.xlarge to stop immediate evictions.\n"
            "3. Ran a throttled SCAN script to attach 24h TTLs to orphaned onboarding keys.\n"
            "4. Patched the mobile onboarding service to enforce explicit EX=86400 on every SET."
        ),
        "preventive_actions": (
            "Alert on evicted_keys > 0 and memory usage > 80%. Add CI linter rule ensuring cache writes specify TTL."
        ),
        "days_ago": 20,
        "resolution_hours": 2.4,
        "retrieval_count": 4,
        "helpful_votes": 4,
    },
    {
        "title": "Kubernetes worker pods stuck in CrashLoopBackOff (OOMKilled)",
        "description": (
            "Multiple invoice-worker pods on EKS repeatedly restarted with exit code 137 "
            "(OOMKilled). Queue backlog grew to 45k pending jobs while pods cycled every "
            "90 seconds after processing large monthly PDF batches."
        ),
        "category": "Infrastructure",
        "severity": "High",
        "status": "Resolved",
        "affected_service": "invoice-worker",
        "tags": "kubernetes,oomkilled,exit-137,crashloopbackoff,memory",
        "root_cause": (
            "Batch PDF generator loaded entire rendered PDFs into memory concurrently before uploading "
            "to S3, exceeding the container memory limit of 1Gi."
        ),
        "resolution_notes": (
            "1. Increased pod memory limits from 1Gi to 2Gi as immediate mitigation.\n"
            "2. Limited worker concurrency per pod from 8 to 3 threads.\n"
            "3. Refactored PDF generation to stream chunks directly to temporary disk/S3 multipart upload.\n"
            "4. Verified steady RSS under 620Mi across 24h and drained backlog."
        ),
        "preventive_actions": (
            "Enable VPA recommendations, add alert on container restart count > 3 in 10m, and benchmark peak memory with large payloads."
        ),
        "days_ago": 17,
        "resolution_hours": 1.5,
        "retrieval_count": 5,
        "helpful_votes": 5,
    },
    {
        "title": "API gateway returning 502 Bad Gateway after rolling deploy",
        "description": (
            "Following a routine release of catalog-service, NGINX ingress logged 'upstream prematurely "
            "closed connection while reading response header from upstream' and clients received spikes "
            "of HTTP 502 Bad Gateway errors lasting 3-5 minutes."
        ),
        "category": "API & Gateway",
        "severity": "High",
        "status": "Resolved",
        "affected_service": "catalog-service",
        "tags": "nginx,502,bad-gateway,keepalive,graceful-shutdown,deploy",
        "root_cause": (
            "Gunicorn/Uvicorn pods terminated immediately on SIGTERM without draining in-flight HTTP "
            "keep-alive requests, and app keep-alive timeout (5s) was shorter than NGINX upstream keep-alive (65s)."
        ),
        "resolution_notes": (
            "1. Added a preStop lifecycle hook (sleep 10) so kube-proxy removes the pod before SIGTERM.\n"
            "2. Aligned application keep-alive timeout to 75s (greater than load balancer idle timeout of 60s).\n"
            "3. Configured terminationGracePeriodSeconds=45 and verified zero 502s during canary rollout."
        ),
        "preventive_actions": (
            "Standardize Helm chart lifecycle hooks and keep-alive settings across all HTTP microservices."
        ),
        "days_ago": 15,
        "resolution_hours": 1.2,
        "retrieval_count": 7,
        "helpful_votes": 6,
    },
    {
        "title": "Expired TLS certificate blocking webhook callbacks",
        "description": (
            "External payment provider webhooks failed with SSL_ERROR_EXPIRED_CERT_ALERT against "
            "hooks.incidentiq.internal. Monitoring showed 100% failure on incoming settlement events."
        ),
        "category": "Security",
        "severity": "Critical",
        "status": "Resolved",
        "affected_service": "webhooks-ingress",
        "tags": "tls,ssl,certificate,expired,cert-manager,webhook",
        "root_cause": (
            "cert-manager ACME HTTP-01 challenge was blocked by a newly added WAF rate-limit rule on "
            "/.well-known/acme-challenge/*, silently preventing automatic certificate renewal."
        ),
        "resolution_notes": (
            "1. Added WAF allowlist rule for /.well-known/acme-challenge/* path.\n"
            "2. Deleted the stale CertificateRequest and triggered renewal via cmctl renew webhooks-tls.\n"
            "3. Verified new TLS chain expiry (+90 days) and replayed missed webhooks from provider queue."
        ),
        "preventive_actions": (
            "Add synthetic alert firing when any TLS certificate has < 21 days remaining and when cert-manager renewal fails twice."
        ),
        "days_ago": 13,
        "resolution_hours": 0.9,
        "retrieval_count": 2,
        "helpful_votes": 2,
    },
    {
        "title": "Kafka consumer group lag surging on notifications-worker",
        "description": (
            "Email and push notifications were delayed by 35+ minutes. Kafka consumer group "
            "notifications-v2 showed lag climbing above 180k messages with frequent consumer rebalances."
        ),
        "category": "Messaging & Queues",
        "severity": "High",
        "status": "Resolved",
        "affected_service": "notifications-worker",
        "tags": "kafka,consumer-lag,rebalance,max-poll-interval,queue",
        "root_cause": (
            "Slow downstream SMTP provider responses caused batch processing to exceed "
            "max.poll.interval.ms (300s), triggering continuous group rebalances (stop-the-world loops)."
        ),
        "resolution_notes": (
            "1. Reduced max.poll.records from 500 to 50 and increased max.poll.interval.ms to 600000.\n"
            "2. Added 5s socket timeout + retry with exponential backoff on the SMTP client.\n"
            "3. Scaled partitions and consumer replicas from 6 to 12 temporarily to burn down lag in 18 minutes."
        ),
        "preventive_actions": (
            "Adopt cooperative sticky assignor, monitor CommitFailedException rates, and isolate slow email vendors into a DLQ."
        ),
        "days_ago": 11,
        "resolution_hours": 2.1,
        "retrieval_count": 3,
        "helpful_votes": 3,
    },
    {
        "title": "CoreDNS intermittent resolution failures across staging & prod",
        "description": (
            "Internal service-to-service calls failed sporadically with 'Temporary failure in name "
            "resolution' and getaddrinfo EAI_AGAIN, spiking error rates across auth and billing services."
        ),
        "category": "Networking",
        "severity": "High",
        "status": "Resolved",
        "affected_service": "cluster-dns",
        "tags": "dns,coredns,eai-again,networking,conntrack,ndots",
        "root_cause": (
            "Default Kubernetes ndots:5 multiplied external DNS queries by 5x, saturating node "
            "conntrack tables and causing UDP packet drops in CoreDNS pods."
        ),
        "resolution_notes": (
            "1. Scaled CoreDNS from 2 to 6 replicas with PodAntiAffinity and raised CPU limits.\n"
            "2. Enabled NodeLocal DNSCache to absorb repeated lookups locally.\n"
            "3. Lowered ndots:2 on high-RPS HTTP deployments calling external APIs."
        ),
        "preventive_actions": (
            "Track node nf_conntrack_count saturation and CoreDNS SERVFAIL/latency SLOs."
        ),
        "days_ago": 9,
        "resolution_hours": 1.7,
        "retrieval_count": 2,
        "helpful_votes": 2,
    },
    {
        "title": "OAuth JWT token validation failing with 401 on eu-west nodes",
        "description": (
            "Approximately 18% of authenticated API requests hitting eu-west-1 API nodes failed with "
            "HTTP 401 'Token not yet valid (nbf claim)'. US regions were unaffected."
        ),
        "category": "Authentication",
        "severity": "Medium",
        "status": "Resolved",
        "affected_service": "auth-gateway",
        "tags": "oauth,jwt,401,ntp,clock-skew,nbf",
        "root_cause": (
            "NTP daemon (chronyd) stopped after a kernel update on two eu-west-1 worker nodes, "
            "causing system clocks to drift 48 seconds behind the token issuer."
        ),
        "resolution_notes": (
            "1. Cordoned affected nodes and restarted chronyd to resynchronize system clocks.\n"
            "2. Added 30s leeway to JWT nbf/exp validation in auth-gateway middleware.\n"
            "3. Verified chronyc tracking offset < 5ms across all cluster nodes."
        ),
        "preventive_actions": (
            "Add node clock drift Prometheus alert (> 2s offset) and enable NTP health checks in node bootstrap."
        ),
        "days_ago": 7,
        "resolution_hours": 0.8,
        "retrieval_count": 1,
        "helpful_votes": 1,
    },
    {
        "title": "High CPU spike from unindexed JSONB query in reporting-api",
        "description": (
            "RDS primary CPU pinned at 98% every morning at 09:00 UTC. Reporting dashboard queries "
            "took 28+ seconds and slowed concurrent OLTP writes across the platform."
        ),
        "category": "Performance",
        "severity": "Medium",
        "status": "Resolved",
        "affected_service": "reporting-api",
        "tags": "postgresql,jsonb,index,cpu,slow-query,performance",
        "root_cause": (
            "A scheduled morning digest filtered on metadata->>'tenant_tier' without an expression index, "
            "forcing sequential scans over 14M rows."
        ),
        "resolution_notes": (
            "1. Created a concurrent partial B-tree index on (metadata->>'tenant_tier') WHERE archived = false.\n"
            "2. Routed heavy reporting queries to the PostgreSQL read replica.\n"
            "3. Query duration dropped from 28.4s to 110ms and primary CPU returned to 22%."
        ),
        "preventive_actions": (
            "Require EXPLAIN ANALYZE on new reporting queries in PR review and enable pg_stat_statements alerts."
        ),
        "days_ago": 5,
        "resolution_hours": 1.1,
        "retrieval_count": 1,
        "helpful_votes": 1,
    },
    {
        "title": "Redis ReadTimeoutError and elevated latency in checkout-service",
        "description": (
            "Checkout cart service is experiencing sporadic ReadTimeoutError against Redis cache "
            "with p99 latency rising above 320ms during evening peak traffic. Seeing early key "
            "evictions on cache-cluster-02."
        ),
        "category": "Infrastructure",
        "severity": "High",
        "status": "Investigating",
        "affected_service": "checkout-service",
        "tags": "redis,timeout,latency,eviction,cart",
        "root_cause": "",
        "resolution_notes": "",
        "preventive_actions": "",
        "days_ago": 2,
        "resolution_hours": None,
        "retrieval_count": 0,
        "helpful_votes": 0,
    },
    {
        "title": "Kafka consumer lag growing on audit-events processor",
        "description": (
            "audit-events consumer group lag crossed 95k messages in the past 40 minutes. "
            "Logs show repeated rebalance notifications and CommitFailedException errors after "
            "downstream storage calls slowed down."
        ),
        "category": "Messaging & Queues",
        "severity": "Medium",
        "status": "Investigating",
        "affected_service": "audit-events",
        "tags": "kafka,consumer-lag,rebalance,commitfailed",
        "root_cause": "",
        "resolution_notes": "",
        "preventive_actions": "",
        "days_ago": 1,
        "resolution_hours": None,
        "retrieval_count": 0,
        "helpful_votes": 0,
    },
    {
        "title": "Too many connections error on PostgreSQL pool in payments-api",
        "description": (
            "payments-api pods are logging 'QueuePool limit of size 20 overflow 10 reached' and "
            "occasional 'FATAL: sorry, too many clients already' from the primary PostgreSQL database "
            "following a traffic burst after the promo email blast."
        ),
        "category": "Database",
        "severity": "Critical",
        "status": "Open",
        "affected_service": "payments-api",
        "tags": "postgresql,connection-pool,too-many-clients,timeout",
        "root_cause": "",
        "resolution_notes": "",
        "preventive_actions": "",
        "days_ago": 0,
        "resolution_hours": None,
        "retrieval_count": 0,
        "helpful_votes": 0,
    },
    {
        "title": "billing-worker pods in CrashLoopBackOff with exit code 137",
        "description": (
            "Three billing-worker pods restarted repeatedly with OOMKilled (exit code 137) while "
            "generating bulk end-of-week PDF statements. Memory usage climbs linearly past 1Gi limit "
            "within 60 seconds of picking up a batch job."
        ),
        "category": "Infrastructure",
        "severity": "High",
        "status": "Open",
        "affected_service": "billing-worker",
        "tags": "kubernetes,oomkilled,crashloopbackoff,exit-137,pdf",
        "root_cause": "",
        "resolution_notes": "",
        "preventive_actions": "",
        "days_ago": 0,
        "resolution_hours": None,
        "retrieval_count": 0,
        "helpful_votes": 0,
    },
    {
        "title": "Intermittent HTTP 502 Bad Gateway on search-api during deploy",
        "description": (
            "During rolling deployments of search-api, NGINX ingress logs upstream prematurely closed "
            "connection errors and external clients see brief 502 Bad Gateway spikes for 2-4 minutes "
            "until all new pods stabilize."
        ),
        "category": "API & Gateway",
        "severity": "Medium",
        "status": "Open",
        "affected_service": "search-api",
        "tags": "nginx,502,bad-gateway,deploy,keepalive",
        "root_cause": "",
        "resolution_notes": "",
        "preventive_actions": "",
        "days_ago": 0,
        "resolution_hours": None,
        "retrieval_count": 0,
        "helpful_votes": 0,
    },
]
