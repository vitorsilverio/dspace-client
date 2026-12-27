#!/bin/bash
set -e
cd /dspace/config
# Turns on what DSpace ships in comments: the steps for access, Creative Commons and COAR Notify in a submission, and
# two workflows
sed -i '/submission-process name="traditional"/,/<\/submission-process>/ s#<!-- *\(<step id="\(itemAccessConditions\|cclicense\|coarnotify\)"/>\) *-->#\1#' item-submission.xml
sed -i 's#<!-- *\(<entry key="123456789/[45]" .*/>\) *-->#\1#' spring/api/workflow.xml
if [ ! -f /tmp/configured ]; then
  # Items only get a DOI when an administrator asks for it. Nothing sends them to DataCite
  sed -i '/<\/beans>/d' spring/api/identifier-service.xml
  cat >> spring/api/identifier-service.xml <<'XML'
  <bean id="org.dspace.identifier.DOIIdentifierProvider" class="org.dspace.identifier.VersionedDOIIdentifierProvider">
    <property name="configurationService" ref="org.dspace.services.ConfigurationService"/>
    <property name="DOIConnector" ref="org.dspace.identifier.doi.DOIConnector"/>
    <property name="filter" ref="type_filter"/>
  </bean>
  <bean id="org.dspace.identifier.doi.DOIConnector" class="org.dspace.identifier.doi.DataCiteConnector">
    <property name="DATACITE_SCHEME" value="http"/>
    <property name="DATACITE_HOST" value="idp"/>
    <property name="DATACITE_DOI_PATH" value="/doi/"/>
    <property name="DATACITE_METADATA_PATH" value="/metadata/"/>
    <property name="disseminationCrosswalkName" value="DataCite"/>
  </bean>
</beans>
XML
  # Fills the ORCID queue when an item changes, which DSpace 7 to 9 don't do by default
  sed -i '/^event.dispatcher.default.consumers/{/orcidqueue/!s/$/, orcidqueue/}' dspace.cfg
  # Lets the REST API run the script that looks for suggestions, which is only for the command line. DSpace 7 has none
  sed -i '/<\/beans>/d' spring/rest/scripts.xml
  sed -n '/<bean id="import-\(openaire\|loader\)-suggestions"/,/<\/bean>/p' spring/api/scripts.xml \
    | sed 's/<bean /<bean primary="true" /; s/Cli\(ScriptConfiguration\)\?"/\1"/' >> spring/rest/scripts.xml
  echo '</beans>' >> spring/rest/scripts.xml
  # A field that is a group of others, which are in a form of their own. DSpace has them since version 10
  if [ -f modules/metadata-security.cfg ]; then
    sed -i '/<form-definitions>/r /dev/stdin' submission-forms.xml <<'XML'
  <form name="traditionalpagetwo-dc-contributor-editor">
    <row>
      <field>
        <dc-schema>dc</dc-schema><dc-element>contributor</dc-element><dc-qualifier>editor</dc-qualifier>
        <repeatable>false</repeatable><label>Name</label><input-type>onebox</input-type>
        <hint>The name of the editor.</hint><required>You must enter a name.</required>
      </field>
      <field>
        <dc-schema>oairecerif</dc-schema><dc-element>editor</dc-element><dc-qualifier>affiliation</dc-qualifier>
        <repeatable>false</repeatable><label>Affiliation</label><input-type>onebox</input-type>
        <hint>Where the editor works.</hint><required></required>
      </field>
    </row>
  </form>
XML
    sed -i '/<form name="traditionalpagetwo">/r /dev/stdin' submission-forms.xml <<'XML'
    <row>
      <field>
        <dc-schema>dc</dc-schema><dc-element>contributor</dc-element><dc-qualifier>editor</dc-qualifier>
        <repeatable>true</repeatable><label>Editors</label><input-type>inline-group</input-type>
        <hint>The editors and where each one works.</hint><required></required>
      </field>
    </row>
XML
  fi
  touch /tmp/configured
fi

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
