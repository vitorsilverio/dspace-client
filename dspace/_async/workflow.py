# Made from dspace/workflow.py by scripts/make_async.py. Change that file instead of this one

from dspace._async._http import AsyncDSpaceHttp
from dspace._http import Ref
from dspace._http import ref_id
from dspace.dspace_objects import ClaimedTask
from dspace.dspace_objects import DSpaceEPerson
from dspace.dspace_objects import DSpaceEPersonGroup
from dspace.dspace_objects import DSpaceResponsePage
from dspace.dspace_objects import PoolTask
from dspace.dspace_objects import WorkflowAction
from dspace.dspace_objects import WorkflowDefinition
from dspace.dspace_objects import WorkflowItem
from dspace.dspace_objects import WorkflowStep
from dspace.workflow import CLAIMED
from dspace.workflow import DEFINITIONS
from dspace.workflow import ITEMS
from dspace.workflow import POOL
from dspace.workflow import _task_path


class AsyncWorkflowMixin(AsyncDSpaceHttp):
    """Submissions in the review, and the tasks of the reviewers."""

    # Submissions in the review. The methods that fill in a submission work for them too

    async def get_workflow_items(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """Every submission that is in the review. Only administrators can list them."""
        return await self._get_page(ITEMS, page, size)

    async def get_eperson_workflow_items(self, eperson: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The submissions of a user that are in the review."""
        return await self._get_page(f"{ITEMS}/search/findBySubmitter", page, size, uuid=ref_id(eperson))

    async def get_workflow_item(self, workflow_item: Ref) -> WorkflowItem:
        """Get a submission that is in the review by its id."""
        return await self._get(WorkflowItem, f"{ITEMS}/{ref_id(workflow_item)}")

    async def find_workflow_item_of_item(self, item: Ref) -> WorkflowItem | None:
        """The submission in the review that an item is in, or None."""
        return await self._get_optional(WorkflowItem, f"{ITEMS}/search/item", uuid=ref_id(item))

    async def get_workflow_item_step(self, workflow_item: Ref) -> WorkflowStep:
        """The step of the review where a submission is."""
        return await self._get(WorkflowStep, f"{ITEMS}/{ref_id(workflow_item)}/step", embed="workflowactions")

    async def return_to_submitter(self, workflow_item: Ref):
        """Take a submission out of the review, whatever the step, for the submitter to change it.

        Only administrators can. A reviewer uses ``reject_task`` instead.
        """
        await self._request("DELETE", f"{ITEMS}/{ref_id(workflow_item)}")

    async def delete_workflow_item(self, workflow_item: Ref):
        """Delete a submission that is in the review, with its item and files. Only administrators can."""
        await self._request("DELETE", f"{ITEMS}/{ref_id(workflow_item)}", params={"expunge": "true"})

    # Tasks

    async def get_pool_tasks(self, eperson: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The reviews that a user can take."""
        return await self._get_page(f"{POOL}/search/findByUser", page, size, uuid=ref_id(eperson))

    async def get_claimed_tasks(self, eperson: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The reviews that a user took and has not finished."""
        return await self._get_page(f"{CLAIMED}/search/findByUser", page, size, uuid=ref_id(eperson))

    async def get_pool_task(self, task: Ref) -> PoolTask:
        """Get a review that someone can take by its id."""
        return await self._get(PoolTask, f"{POOL}/{ref_id(task)}")

    async def get_claimed_task(self, task: Ref) -> ClaimedTask:
        """Get a review that someone took by its id."""
        return await self._get(ClaimedTask, f"{CLAIMED}/{ref_id(task)}")

    async def find_pool_task(self, item: Ref) -> PoolTask | None:
        """The review of an item that the current user can take, or None."""
        return await self._get_optional(PoolTask, f"{POOL}/search/findByItem", uuid=ref_id(item))

    async def find_claimed_task(self, item: Ref) -> ClaimedTask | None:
        """The review of an item that the current user took, or None."""
        return await self._get_optional(ClaimedTask, f"{CLAIMED}/search/findByItem", uuid=ref_id(item))

    async def get_item_pool_tasks(self, item: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The reviews of an item that anyone can take. Only administrators can list them."""
        return await self._get_page(f"{POOL}/search/findAllByItem", page, size, uuid=ref_id(item))

    async def get_item_claimed_tasks(self, item: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The reviews of an item that anyone took. Only administrators can list them."""
        return await self._get_page(f"{CLAIMED}/search/findAllByItem", page, size, uuid=ref_id(item))

    async def get_task_workflow_item(self, task: PoolTask | ClaimedTask) -> WorkflowItem:
        """The submission to review."""
        return await self._get(WorkflowItem, f"{_task_path(task)}/workflowitem")

    async def get_task_step(self, task: PoolTask | ClaimedTask) -> WorkflowStep:
        """The step of the review that a task is for."""
        return await self._get(WorkflowStep, f"{_task_path(task)}/step", embed="workflowactions")

    async def get_task_action(self, task: ClaimedTask) -> WorkflowAction:
        """What the reviewer can do. The options are the names for ``perform_task``."""
        return await self._get(WorkflowAction, f"{_task_path(task)}/action")

    async def get_task_owner(self, task: ClaimedTask) -> DSpaceEPerson:
        """The user who took a task."""
        return await self._get(DSpaceEPerson, f"{_task_path(task)}/owner")

    async def get_task_group(self, task: PoolTask) -> DSpaceEPersonGroup | None:
        """The group whose members can take a task, or None when it is for one user."""
        return await self._get_optional(DSpaceEPersonGroup, f"{_task_path(task)}/group")

    async def get_task_eperson(self, task: PoolTask) -> DSpaceEPerson | None:
        """The user who can take a task, or None when it is for a group."""
        return await self._get_optional(DSpaceEPerson, f"{_task_path(task)}/eperson")

    async def claim_task(self, task: PoolTask) -> ClaimedTask:
        """Take a review, so that nobody else does it."""
        return ClaimedTask(**(await self._send_links("POST", CLAIMED, _task_path(task))).json())

    async def return_task(self, task: ClaimedTask):
        """Give a review back, for someone else to take."""
        await self._request("DELETE", _task_path(task))

    async def approve_task(self, task: ClaimedTask):
        """Approve the submission. It goes to the next step, or is archived after the last one."""
        await self.perform_task(task, submit_approve="true")

    async def reject_task(self, task: ClaimedTask, reason: str):
        """Send the submission back to the submitter, who receives the reason."""
        await self.perform_task(task, submit_reject="true", reason=reason)

    async def score_task(self, task: ClaimedTask, score: int, review: str | None = None):
        """Give the submission a score, in a workflow that asks for one."""
        # The contract calls it description, and the server review
        options = {} if review is None else {"review": review}
        await self.perform_task(task, submit_score="true", score=str(score), **options)

    async def select_reviewers(self, task: ClaimedTask, *reviewers: Ref):
        """Choose who does the next step, in a workflow that asks for it."""
        await self.perform_task(task, submit_select_reviewer="true", eperson=[ref_id(user) for user in reviewers])

    async def perform_task(self, task: ClaimedTask, **options: str | list[str]):
        """Do any of the options of ``get_task_action``, such as ``submit_approve="true"``."""
        await self._request("POST", _task_path(task), data=options)

    # How the server is set up

    async def get_workflow_definitions(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """Every workflow that the server has."""
        return await self._get_page(DEFINITIONS, page, size)

    async def get_workflow_definition(self, name: str) -> WorkflowDefinition:
        """Get a workflow by its name."""
        return await self._get(WorkflowDefinition, f"{DEFINITIONS}/{ref_id(name)}")

    async def find_workflow_definition(self, collection: Ref) -> WorkflowDefinition:
        """The workflow of a collection."""
        return await self._get(WorkflowDefinition, f"{DEFINITIONS}/search/findByCollection", uuid=ref_id(collection))

    async def get_workflow_steps(self, name: str, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The steps of a workflow. name is the one of the definition."""
        return await self._get_page(f"{DEFINITIONS}/{ref_id(name)}/steps", page, size)

    async def get_workflow_collections(self, name: str, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The collections that use a workflow. name is the one of the definition."""
        return await self._get_page(f"{DEFINITIONS}/{ref_id(name)}/collections", page, size)

    async def get_workflow_step(self, step: Ref) -> WorkflowStep:
        """Get a step by its name, with its actions."""
        return await self._get(WorkflowStep, f"api/config/workflowsteps/{ref_id(step)}", embed="workflowactions")

    async def get_workflow_action(self, action: Ref) -> WorkflowAction:
        """Get an action by its name, with its options."""
        return await self._get(WorkflowAction, f"api/config/workflowactions/{ref_id(action)}")
