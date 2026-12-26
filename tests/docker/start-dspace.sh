#!/bin/bash
set -e
cd /dspace/config
# Turns on what DSpace ships in comments: the steps for access and Creative Commons in a submission, and two workflows
sed -i '/submission-process name="traditional"/,/<\/submission-process>/ s#<!-- *\(<step id="\(itemAccessConditions\|cclicense\)"/>\) *-->#\1#' item-submission.xml
sed -i 's#<!-- *\(<entry key="123456789/[45]" .*/>\) *-->#\1#' spring/api/workflow.xml

/dspace/bin/dspace database migrate
/dspace/bin/dspace create-administrator -e admin@example.org -f Test -l Admin -p admin -c en
# The entity types, such as Person and Publication
/dspace/bin/dspace initialize-entities -f /dspace/config/entities/relationship-types.xml
# Only the first time, because the handles have to be the first ones
if [ ! -f /tmp/structure.xml ]; then
  /dspace/bin/dspace structure-builder -f /structure.xml -o /tmp/structure.xml -e admin@example.org
fi
if [ -f /dspace/webapps/server-boot.jar ]; then
  exec java -jar /dspace/webapps/server-boot.jar
fi
# DSpace 7 runs in Tomcat
exec catalina.sh run
