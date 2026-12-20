TF ?= terraform
DIR := terraform

.PHONY: init plan apply outputs down

init:     ## Download providers
	$(TF) -chdir=$(DIR) init

plan:     ## Show what would change
	$(TF) -chdir=$(DIR) plan

apply:    ## Create or update the stack
	$(TF) -chdir=$(DIR) apply

outputs:  ## App URL, Cognito IDs, and the GitHub variables for the deploy workflow
	$(TF) -chdir=$(DIR) output

down:     ## Tear everything down (stops all charges)
	$(TF) -chdir=$(DIR) destroy
