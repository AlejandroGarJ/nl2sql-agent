# PostgreSQL 16 preloaded with the Pagila sample database (a DVD rental store)
# and a read-only role for the agent.
FROM postgres:16

# Pagila v3.1.0, pinned by commit and checksum: the build fails loudly if the
# upstream files ever change. Pagila is distributed under the PostgreSQL License.
ARG PAGILA_URL=https://raw.githubusercontent.com/devrimgunduz/pagila/fef9675714cfba1756df4719b5e36075a7ddf90e

ADD --checksum=sha256:8ce358e4c8014087b85296694a0893887bd7a4190e3ce407f2721b86b98e5707 \
    ${PAGILA_URL}/pagila-schema.sql /docker-entrypoint-initdb.d/01-pagila-schema.sql
ADD --checksum=sha256:fb81bec377687c83e11d2a24916ae28656d85550bf0ada798305bf7e2af9823b \
    ${PAGILA_URL}/pagila-data.sql /docker-entrypoint-initdb.d/02-pagila-data.sql
COPY init/03-readonly-role.sh /docker-entrypoint-initdb.d/03-readonly-role.sh

# Strip Windows line endings in case the repo was checked out with CRLF.
RUN sed -i 's/\r$//' /docker-entrypoint-initdb.d/*.sh \
    && chmod 644 /docker-entrypoint-initdb.d/*.sql && chmod 755 /docker-entrypoint-initdb.d/*.sh
