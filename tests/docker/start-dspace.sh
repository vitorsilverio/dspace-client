#!/bin/bash
set -e
/dspace/bin/dspace database migrate
/dspace/bin/dspace create-administrator -e admin@example.org -f Test -l Admin -p admin -c en
# The entity types, such as Person and Publication
/dspace/bin/dspace initialize-entities -f /dspace/config/entities/relationship-types.xml
if [ -f /dspace/webapps/server-boot.jar ]; then
  exec java -jar /dspace/webapps/server-boot.jar
fi
# DSpace 7 runs in Tomcat
exec catalina.sh run
