# npmatch AWS reference design

This directory contains Terraform for a proposed AWS topology, separate from the [documented public entry points](../../README.md#data-and-hosting). It is not evidence of a deployed or production-ready AWS environment. The root configuration references local modules that are not all present, and its application configuration and routing have not been validated against current services. Do not assume it can be applied as-is. Reconciling and validating the design is tracked in [#35](https://github.com/kodingkin/npmatch/issues/35).

The intended design includes AWS networking, container registries and ECS services, an application load balancer, PostgreSQL, Qdrant storage and an ingestion task. Actual resource wiring, costs, credentials, service URLs and persistence require review before any deployment. Terraform provisioning and teardown can incur charges and affect data; neither is part of the local quickstart.
