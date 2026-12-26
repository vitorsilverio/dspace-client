#!/bin/bash
# Creates the cores that DSpace needs, then starts Solr
set -e
init-var-solr
for core in authority oai search statistics qaevent suggestion audit; do
  configset="/opt/solr/server/solr/configsets/$core"
  # Older DSpace versions have fewer cores
  if [ -d "$configset" ]; then
    precreate-core "$core" "$configset"
    cp -r "$configset/." "$core"
  fi
done
chown -R solr:solr /var/solr
exec runuser -u solr -- solr-foreground
