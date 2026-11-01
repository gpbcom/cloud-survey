[Yandex Cloud documentation](../../index.md) > [Yandex Cloud Billing](../index.md) > [Concepts](index.md) > Free tier

# Free tier


Some Yandex Cloud services offer special plans where certain amounts of services are provided free of charge. These are selected to enable you to develop and launch a small service, website, or application, or try out the service features.

After you spend the free amount of services, you will be charged at the applicable rate. The unused balance of free services is reset at the end of the month.

{% note info %}

Free tier applies to billing accounts. If multiple organizations or clouds are linked to a billing account, the tag counts all the resources they consume. 

For example, Cloud-1 and Cloud-2 are linked to a billing account. Cloud-1 has consumed 500,000 function calls, and Cloud-2 600,000 function calls a month. For function calls, free tier is 1,000,000. This is our calculation of the number of billable function calls:

> (500,000 + 600,000) - 1,000,000 = 100,000

{% endnote %}

To calculate the cost of using the services, use our [calculator](https://yandex.cloud/en/prices#calculator) on the Yandex Cloud website or see the .


Free tier applies to the following services:
* [Yandex API Gateway](#api-gw)
* [Yandex Cloud DNS](#dns)
* [Yandex Cloud Functions](#sf)
* [Yandex Cloud Logging](#logging)
* [Yandex Cloud Postbox](#postbox)
* [Yandex Compute Cloud](#compute)
* [Yandex Container Registry](#cr)
* [Yandex Data Processing](#dataproc)
* [Yandex Data Streams](#yds)
* [Yandex Data Transfer](#transfer)
* [Yandex IoT Core](#iot)
* [Yandex Managed Service for YDB](#ydb)
* [Yandex Message Queue](#message-queue)
* [Monium](#monium)
* [Yandex Monitoring](#monitoring)
* [Yandex Object Storage](#objstorage)
* [Yandex Query](#yq)
* [Yandex Serverless Containers](#serverless-containers)
* [Yandex SmartCaptcha](#smartcaptcha)
* [Yandex Smart Web Security](#smartwebsecurity)
* [Yandex Virtual Private Cloud](#vpc)

## Yandex API Gateway {#api-gw}

[Yandex API Gateway](../../api-gateway/quickstart/index.md) is an API gateway management service supporting [OpenAPI 3.0](https://github.com/OAI/OpenAPI-Specification) and extensions for compatibility with other cloud services.

The first 100000 requests to API gateways each month are not charged.

After you spend the free amount of services, you will be charged at the applicable [rate](../../api-gateway/pricing.md).

The unused balance of free services is reset at the end of the month.

## Yandex Cloud DNS {#dns}

[Yandex Cloud DNS](../../dns/quickstart.md) is a DNS zone and domain name management tool for your resources.

You do not pay for:
* First 1,000,000 recursive DNS queries each month.
* Queries to [internal](../../dns/concepts/dns-zone.md#private-zones) and [service](../../dns/concepts/dns-zone.md#service-zones) zones.
* Queries for domain names of Yandex Cloud services — both from VMs and from the internet.
* Service zones.

After you spend the free amount of services, you will be charged at the applicable [rate](../../dns/pricing.md).

The unused balance of free services is reset at the end of the month.

## Yandex Cloud Functions {#sf}

The [Yandex Cloud Functions](../../functions/quickstart/index.md) service allows you to run your applications in a secure, fault-tolerant, and scalable environment without creating or maintaining VMs.

The following initial amounts are offered free of charge each month:

* 1000000 function invocations.
* 10 GB×hour of function execution.

After you spend the free amount of services, you will be charged at the applicable [rate](../../functions/pricing.md).

The unused balance of free services is reset at the end of the month.

## Yandex Cloud Logging {#logging}

[Yandex Cloud Logging](../../logging/quickstart.md) allows you to read and write logs of services and user applications by grouping messages into log groups.

You get the following at no charge every month:
* First 5 GB of data logging.
* First 1 GB of data storage.

After you spend the free amount of services, you will be charged at the applicable [rate](../../logging/pricing.md).

The unused balance of free services is reset at the end of the month.

## Yandex Cloud Postbox {#postbox}

[Yandex Cloud Postbox](../../postbox/quickstart.md) is a transaction email service.

You get the first 2,000 outbound emails at no charge every month.

After you spend the free amount of services, you will be charged at the applicable [rate](../../postbox/pricing.md).

The unused balance of free services is reset at the end of the month.

## Yandex Compute Cloud {#compute}

[Yandex Compute Cloud](../../compute/quickstart/index.md) provides scalable computing capacity to create and manage virtual machines. The service supports [preemptible](../../compute/concepts/preemptible-vm.md) VMs and fault-tolerant [instance groups](../../compute/concepts/instance-groups/index.md).

You do not pay for:
* Time the VM was turned off
* Use of the Instance Groups component
* vCPU and RAM of VMs running on a dedicated host

## Yandex Container Registry {#cr}

[Yandex Container Registry](../../container-registry/quickstart/index.md), the Docker image storage and distribution service.

You get the following at no charge every month:
* First six vulnerability scans of different Docker images.
* Six subsequent vulnerability scans of any Docker images.

After you spend the free amount of services, you will be charged at the applicable [rate](../../container-registry/pricing.md).

The unused balance of free services is reset at the end of the month.

## Yandex Data Processing {#dataproc}

[Yandex Data Processing](../../data-proc/quickstart.md) assists in deploying Apache Hadoop® and Apache Spark™ clusters in a Yandex Cloud infrastructure. The cluster size, node capacity, and the selection of Apache® services (Spark™, HDFS, YARN, Hive, HBase®, Oozie™, Sqoop™, Flume™, Tez®, Zeppelin™) are all up to you.

Apache Hive™ Metastore clusters are not charged.

## Yandex Data Streams {#yds}

[Yandex Data Streams](../../data-streams/quickstart/index.md) is a scalable service that allows you to manage data streams in real time. Data Streams continuously collects data from various sources, including web browsing history and application and system logs. The service API is compatible with the Amazon Kinesis Data Streams API.

You get the first 744 hours of data storage and data stream maintenance with the following characteristics at no charge every month:

* Segment write speed: no more than 128 KBps.
* Message retention period: 1 hour.
* Number of data units written per month: no more than 2 million.

After you spend the free amount of services, you will be charged at the applicable [rate](../../data-streams/pricing.md).

The unused balance of free services is reset at the end of the month.

## Yandex Data Transfer {#transfer}

[Yandex Data Transfer](../../data-transfer/quickstart.md) enables logical data transfer between sources and targets. DBMS, object storage, or message brokers can be used as sources and targets.

You get the first 100,000,000 transferred strings at no charge every month.

After you spend the free amount of services, you will be charged at the applicable [rate](../../data-transfer/pricing.md).

The unused balance of free services is reset at the end of the month.

## Yandex IoT Core {#iot}

[Yandex IoT Core](../../iot-core/quickstart.md) is a cloud-based fault-tolerant MQTT server that ensures secure two-way communication between devices and local or cloud resources.

The first 100000 messages each month are free of charge.

After you spend the free amount of services, you will be charged at the applicable [rate](../../iot-core/pricing.md).

The unused balance of free services is reset at the end of the month.

## Yandex Managed Service for YDB {#ydb}

With [Yandex Managed Service for YDB](../../ydb/quickstart.md), you can deploy and maintain YDB databases in the Yandex Cloud infrastructure.

You get the following at no charge every month:
* First 1,000,000 operations (in Request Units).
* First 1 GB/month of data storage.
* Storing automatic backups (two full backups of your DBs for the last two days).

After you spend the free amount of services, you will be charged at the applicable [rate](../../ydb/pricing/index.md).

The unused balance of free services is reset at the end of the month.

## Yandex Message Queue {#message-queue}

[Yandex Message Queue](../../message-queue/quickstart.md) is a universal, scalable solution to enable messaging between applications. You can use well-known and familiar tools to work with Message Queue, since its API is compatible with the Amazon SQS API.

The first 100000 queue requests are free of charge every month.

After you spend the free amount of services, you will be charged at the applicable [rate](../../message-queue/pricing.md).

The unused balance of free services is reset at the end of the month.

## Monium {#monium}

[Monium](../../monium/quickstart.md) is a platform you can use to monitor and analyze Yandex Cloud services or your own infrastructure and applications.

You get the following at no charge every month:
* Recording automatically collected Yandex Cloud resource metrics.
* Reading metrics via the Monitoring interface and Yandex Cloud console.
* Recording the first 50,000,000 metric values via Prometheus Remote API.
* Reading metric values via Prometheus Remote API.
* Reading logs and traces.

After you spend the free amount of services, you will be charged at the applicable [rate](../../monium/pricing.md).

The unused balance of free services is reset at the end of the month.

## Yandex Monitoring {#monitoring}

[Yandex Monitoring](../../monitoring/quickstart.md) is a tool used to collect and store metrics and also present them as charts on dashboards.

You get the following at no charge every month:
* Recording automatically collected Yandex Cloud resource metrics.
* Reading metrics via the Monitoring interface and Yandex Cloud console.
* Recording the first 50,000,000 metric values via Prometheus Remote API.
* Reading metric values via Prometheus Remote API.

After you spend the free amount of services, you will be charged at the applicable [rate](../../monitoring/pricing.md).

The unused balance of free services is reset at the end of the month.

## Yandex Object Storage {#objstorage}

[Yandex Object Storage](../../storage/quickstart.md) is a universal scalable solution for data storage. It is equally effective for high-load services requiring reliable and fast access to data as well as for projects that do not need any complex storage infrastructure.

Standard storage resources are provided free of charge every month:
* First 1 GB of storage per month
* First 10,000 PUT, POST, PATCH, and LIST operations
* First 100,000 GET, HEAD, and OPTIONS operations

After you spend the free amount of services, you will be charged at the applicable [rate](../../storage/pricing.md).

The unused balance of free services is reset at the end of the month.

## Yandex Query {#yq}

[Yandex Query](../../query/quickstart/index.md) is an interactive, fully managed service for data engineers and analysts. It allows you to run both analytical and real-time streaming queries on structured or semi-structured data using a single SQL dialect.

You get any amount of read data under 10GB at no charge every month.

After you spend the free amount of services, you will be charged at the applicable [rate](../../query/pricing.md).

The unused balance of free services is reset at the end of the month.


## Yandex Serverless Containers {#serverless-containers}

[Yandex Serverless Containers](../../serverless-containers/quickstart/index.md) allows you to run containerized applications in a secure, fault-tolerant, and scalable environment without creating or maintaining VMs.

The following is offered at no extra charge each month:
* The first 1000000 container invocations.
* The first 10 GBxhour of RAM usage when processing requests.
* The first 5 vCPU×hour of RAM usage when processing requests.

After you spend the free amount of services, you will be charged at the applicable [rate](../../serverless-containers/pricing.md).

The unused balance of free services is reset at the end of the month.

## Yandex SmartCaptcha {#smartcaptcha}

[Yandex SmartCaptcha](../../smartcaptcha/quickstart.md) can tell human system users from computers.

You get the first 10,000 requests to the SmartCaptcha API at no charge every month.

After you spend the free amount of services, you will be charged at the applicable [rate](../../smartcaptcha/pricing.md).

The unused balance of free services is reset at the end of the month.

## Yandex Smart Web Security {#smartwebsecurity}

[Yandex Smart Web Security](../../smartwebsecurity/quickstart.md) protects your infrastructure against DDoS attacks and bots at the application layer (L7).

Every month, you get the first 10,000 legitimate requests processed by WAF and security profile rules at no charge.

After you spend the free amount of services, you will be charged at the applicable [rate](../../smartwebsecurity/pricing.md).

The unused balance of free services is reset at the end of the month.

## Yandex Virtual Private Cloud {#vpc}

[Yandex Virtual Private Cloud](../../vpc/quickstart.md) is used for managing cloud networks and enabling cloud resource connections to each other and to the internet.

You get the following at no charge each month:
* First 100 GB of outgoing traffic.
* First 100 GB of outgoing traffic via the NAT gateway.

After you spend the free amount of services, you will be charged at the applicable [rate](../../vpc/pricing.md).

The unused balance of free services is reset at the end of the month.



## Examples of cost calculations with free tier {#examples}

Usage cost is calculated based on the pricing plans of the relevant service and does not include the amount of services provided for free. For example:

### Calculation of function usage cost {#function-example}

Example of calculating the cost of a function with the following specifications:
* **Memory specified when creating the version**: 512 MB
* **Number of function invocations**: 10,000,000
* **Execution time of each invocation**: 800 ms



> $0.0531147456 × ((512 / 1,024) × (800 / 3,600 / 1,000) × 10,000,000 – 10) + $0.1554917784 × ((10,000,000 – 1,000,000) / 1,000,000)
>
> Total: $59.8846625496

Where:
* $0.0531147456: Price per GB/hr.
* 512 / 1,024: Converting MB to GB, since the execution time is calculated in GB/hr.
* 800 / 3,600 / 1,000: Converting milliseconds to hours, since the execution time is calculated in GB/hr.
* 10,000,000: Number of function calls.
* 10: Subtracted since the first 10 GB/hr are free of charge.
* $0.1554917784: Price per 1,000,000 function calls.
* 10,000,000: Number of function calls.
* 1,000,000: Subtracted since the first 1,000,000 calls are free of charge.
* 1,000,000: Divisor to calculate the number of millions of function calls.

### Calculation of API gateway usage cost {api-gateway-example}

Let's assume you created an API gateway that has processed 10,000,000 requests over HTTPS.

This is what this API gateway will cost you:



> $1.166393256 × ((10,000,000 – 100,000) / 1,000,000) = $11.5472932344

Where:

* $1.166393256: Price per 1,000,000 API gateway calls.
* 10,000,000: Number of requests over HTTPS.
* 100,000: Subtracted since the first one hundred thousand calls are free of charge.
* 1,000,000: Divisor used to calculate the number of millions of requests over HTTPS.

### Calculation of Yandex IoT Core usage cost {#iot-example}

As per the pricing policy:
* 100,000 messages are free of charge.
* 900,000 messages come at $1.0656 per 1,000,000 messages.
* 3,000,000 messages come at $0.9836 per 1,000,000 messages.

The cost is calculated as follows:
> 900,000 / 1,000,000 × $1.0656 + 3,000,000 / 1,000,000 × $0.9836
>
> Total: $3.90984